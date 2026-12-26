"""Leer un STEP, un IGES o un BREP como cuerpos (dentro del proceso del motor; solo lo importa `occt_worker`).

Un STEP trae sólidos; un IGES, caras sueltas que hay que coser. Se cose **de menos a más** (`TOLS`), se para en la primera
tolerancia que no deja lados abiertos y se dice cuál fue. Un cuerpo es una pieza solo si está cerrado **y** es válido; si
no, sirve de referencia, con sus lados abiertos. Nada se tapa ni se arregla sin decirlo. El original solo se lee.
"""
from __future__ import annotations

import collections
import hashlib
import os

from OCP.BinTools import BinTools
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
from OCP.BRepTools import BRepTools
from OCP.IGESControl import IGESControl_Reader
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.ShapeFix import ShapeFix_Solid
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_ShapeEnum
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ColorType, XCAFDoc_DocumentTool
from OCP.collections import DataMap_TCollection_AsciiString_TCollection_AsciiString, Sequence_TCollection_AsciiString, Sequence_TDF_Label

from . import occt_exact as EX
from . import occt_ops as O

SHELL = TopAbs_ShapeEnum.TopAbs_SHELL
TOLS = (1e-4, 1e-3, 1e-2, 5e-2)                 # mm; más sería juntar cosas que no van juntas
MAX_BODIES = 200
JUNK = "Open CASCADE STEP translator"                         # el nombre que pone quien exporta sin nombre


def _name(label) -> str:
    a = TDataStd_Name()
    return a.Get().ToExtString().strip() if label.FindAttribute(TDataStd_Name.GetID_s(), a) else ""


def _color(tool, label, shape) -> str:
    c = Quantity_Color()
    for kind in (XCAFDoc_ColorType.XCAFDoc_ColorSurf, XCAFDoc_ColorType.XCAFDoc_ColorGen):
        if tool.GetColor_s(label, kind, c) or tool.GetColor(shape, kind, c):
            return Quantity_Color.ColorToHex_s(c).ToCString()
    return ""


def _face_colors(st, ct, label, loc) -> list:
    """[(cara en su sitio, color)] de las que llevan uno suyo."""
    subs, out = Sequence_TDF_Label(), []
    st.GetSubShapes_s(label, subs)
    for i in range(1, subs.Length() + 1):
        s = st.GetShape_s(subs.Value(i))
        c = _color(ct, subs.Value(i), s) if not s.IsNull() and s.ShapeType() == O.FACE else ""
        if c:
            out.append((s.Moved(loc), c))
    return out


def _walk(st, ct, label, loc, name: str, color: str, out: list, depth: int = 0, faces: list | None = None) -> None:
    """Las formas sueltas de un documento con su sitio, su nombre y su color (`faces` = lista donde dejar además los de sus caras)."""
    if depth > 32:
        raise ValueError("El archivo tiene demasiados niveles de conjuntos")
    real = TDF_Label()
    here = loc.Multiplied(st.GetLocation_s(label)) if st.IsReference_s(label) else loc
    if st.IsReference_s(label) and st.GetReferredShape_s(label, real):
        own = _name(real) or _name(label)
        return _walk(st, ct, real, here, own or name, _color(ct, label, st.GetShape_s(label)) or color, out, depth + 1, faces)
    name = _name(label) or name
    if st.IsAssembly_s(label):
        kids = Sequence_TDF_Label()
        st.GetComponents_s(label, kids)
        for i in range(1, kids.Length() + 1):
            _walk(st, ct, kids.Value(i), here, name, color, out, depth + 1, faces)
        return
    s = st.GetShape_s(label)
    out.append((s.Moved(here), name, _color(ct, label, s) or color))
    if faces is not None:
        faces.append(_face_colors(st, ct, label, here))


def walk(d, faces: list | None = None) -> list:
    """[(forma en su sitio, nombre, color)] de un documento leído."""
    st, ct = XCAFDoc_DocumentTool.ShapeTool_s(d.Main()), XCAFDoc_DocumentTool.ColorTool_s(d.Main())
    free, out = Sequence_TDF_Label(), []
    st.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        _walk(st, ct, free.Value(i), TopLoc_Location(), "", "", out, 0, faces)
    return out


def _read_step(path: str, faces: list | None = None, quick: bool = False) -> tuple[list, str]:
    """`quick`: sin buscar contornos que se cruzan, que crece con el cuadrado de los agujeros de una cara (2.500: de 55 a 3 s). Solo hace
    falta en un archivo sucio, así que quien lo pide comprueba después cada sólido y, si uno no vale, lo lee entero."""
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(True)
    if r.ReadFile(path) != O.IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError("No es un STEP que se pueda leer")
    if quick:                                                  # después de leer: `ReadFile` los borra
        skip = DataMap_TCollection_AsciiString_TCollection_AsciiString()
        for k in ("FixSelfIntersectionMode", "FixIntersectingWiresMode"):
            skip.Bind(TCollection_AsciiString("FixShape." + k), TCollection_AsciiString("0"))
        r.SetShapeFixParameters(skip)
    units = [Sequence_TCollection_AsciiString() for _ in range(3)]
    r.ChangeReader().FileUnits(*units)
    d = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    if not r.Transfer(d):
        raise ValueError("El STEP no trae ninguna forma")
    return walk(d, faces), units[0].Value(1).ToCString() if units[0].Length() else ""


def _read_iges(path: str) -> tuple[list, str]:
    r = IGESControl_Reader()
    if r.ReadFile(path) != O.IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError("No es un IGES que se pueda leer")
    r.TransferRoots()
    s = r.OneShape()
    if s.IsNull():
        raise ValueError("El IGES no trae ninguna forma")
    try:
        unit = r.IGESModel().GlobalSection().UnitName().ToCString()
    except Exception:                                          # noqa: BLE001 - un IGES sin unidad dicha
        unit = ""
    return [(s, "", "")], unit


def _read_brep(path: str) -> tuple[list, str]:
    """La forma tal cual la guarda OCCT (FreeCAD y otros), en texto o en binario. No lleva nombres, colores ni unidades."""
    s = O.TopoDS_Shape()
    with open(path, "rb") as f:
        head = f.read(200)
    if b"CASCADE Topology" not in head and b"DBRep_DrawableShape" not in head:
        raise ValueError("No es un BREP que se pueda leer")
    binary = head.lstrip().startswith(b"Open CASCADE Topology")
    ok = BinTools.Read_s(s, path) if binary else BRepTools.Read_s(s, path, BRep_Builder())
    if not ok or s.IsNull():
        raise ValueError("No es un BREP que se pueda leer")
    return [(s, "", "")], ""


def _loose(shape) -> list:
    """Las caras que no son de ningún sólido."""
    out, ex = [], TopExp_Explorer(shape, O.FACE, O.SOLID)
    while ex.More():
        out.append(ex.Current())
        ex.Next()
    return out


def _sew(faces: list, step) -> tuple[list, float, int]:
    """(cáscaras, tolerancia, lados abiertos) con la menor tolerancia que cierra más."""
    best = None
    for k, tol in enumerate(TOLS):
        step(0.8 * k / len(TOLS), f"Coser a {tol:g} mm".replace(".", ","))
        w = BRepBuilderAPI_Sewing(tol)
        for f in faces:
            w.Add(f)
        w.Perform()
        s = w.SewedShape()
        if s.IsNull():
            continue
        parts = O.subshapes(s, SHELL)
        left = _loose_of_shells(s)
        free = sum(len(_free(x)) for x in [*parts, *left])
        if best is None or free < best[2]:
            best = ([*parts, *left], tol, free)
        if not free:
            break
    if best is None:
        raise ValueError("No se pueden coser las caras")
    return best


def _loose_of_shells(shape) -> list:
    out, ex = [], TopExp_Explorer(shape, O.FACE, SHELL)
    while ex.More():
        out.append(ex.Current())
        ex.Next()
    return out


def _free(shape) -> list:
    """Los lados que solo son de una cara: por ahí está abierto."""
    m = O.Ancestors()
    O.TopExp.MapShapesAndAncestors_s(shape, O.EDGE, O.FACE, m)
    out = []
    for k in range(1, m.Extent() + 1):
        e = TopoDS.Edge(m.FindKey(k))
        fs = O.items(m.FindFromIndex(k))
        if len(fs) == 1 and not BRep_Tool.Degenerated_s(e) and not BRep_Tool.IsClosed_s(e, TopoDS.Face(fs[0])):
            out.append(e)
    return out


def _line(e) -> list:
    q = O.GCPnts_QuasiUniformDeflection(O.BRepAdaptor_Curve(e), 0.2)
    return [O._xyz(q.Value(i)) for i in range(1, q.NbPoints() + 1)] if q.IsDone() else []


def _solid(shell):
    """El sólido de una cáscara cerrada, con el lado de dentro bien puesto."""
    s = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shell)).Solid()
    return TopoDS.Solid(s.Reversed()) if O.volume(s) < 0 else s


def _mend(solid):
    """(sólido válido, si hubo que repararlo) o (el de antes, None) si no se puede."""
    if O.valid(solid):
        return solid, False
    try:
        fx = ShapeFix_Solid(TopoDS.Solid(solid))
        fx.Perform()
        got = O.subshapes(fx.Solid(), O.SOLID)
        if len(got) == 1 and O.valid(got[0]) and not _free(got[0]) and O.volume(got[0]) > 0:
            return got[0], True
    except Exception:                                          # noqa: BLE001
        pass
    return solid, None


def _sig(face) -> dict:
    s = O.surface(face)
    a, c = O.area(face)
    return {"kind": O.SURF.get(s.GetType(), "other"), "area": a, "center": c}


def _import(data, d, progress) -> dict:
    """{path, format} → {unit, bodies: [{file, sha256, name, color, valid, repaired, tol, free, open, volume, …}]}"""
    kind, path = data["format"], data["path"]
    progress(0.02, "Leer el archivo")
    shapes, unit = _read_step(path, quick=True) if kind == "STEP" else _read_brep(path) if kind == "BREP" else _read_iges(path)
    mended, n, step = {}, 0, kind == "STEP"
    total = sum(len(O.subshapes(s, O.SOLID)) for s, _n, _c in shapes) if step else 0
    if total > MAX_BODIES:                                     # antes de mirarlos uno a uno
        raise ValueError(f"El archivo trae {total} cuerpos: como mucho {MAX_BODIES}")
    for k, (s, _name, _color) in enumerate(shapes if step else ()):
        for i, x in enumerate(O.subshapes(s, O.SOLID)):
            progress(0.2 + 0.3 * n / total, "Comprobar los cuerpos")
            mended[k, i], n = (x, False) if O.valid(x) else None, n + 1
    if step and (None in mended.values() or any(_loose(s) for s, _n, _c in shapes)):
        progress(0.2, "Leerlo reparando lo que venga mal")
        shapes, unit = _read_step(path)
        mended = {}
    found = []                                                 # (forma, nombre, color, tolerancia, válido, reparado)
    for k, (s, name, color) in enumerate(shapes):
        base = 0.5 + 0.3 * k / len(shapes) if step else 0.2 + 0.6 * k / len(shapes)
        name = "" if JUNK in name else name
        solids = O.subshapes(s, O.SOLID)
        for i, x in enumerate(solids):
            progress(base, "Comprobar los cuerpos")
            y, fixed = mended.get((k, i)) or _mend(x)
            ok = fixed is not None and not _free(y) and O.volume(y) > 0
            found.append((y, name, color, None, ok, bool(fixed)))
        loose = _loose(s)
        if loose:
            shells, tol, _ = _sew(loose, lambda v, t: progress(base + (0.3 if step else 0.6) * v / len(shapes), t))
            for n, sh in enumerate(shells):
                progress(base + (0.3 if step else 0.6) * (0.8 + 0.2 * n / len(shells)) / len(shapes), "Comprobar los cuerpos")
                if sh.ShapeType() == SHELL and not _free(sh):
                    y, fixed = _mend(_solid(sh))
                    found.append((y, name, color, tol, fixed is not None, bool(fixed)))
                else:
                    found.append((sh, name, color, tol, False, False))
    if not found:
        raise ValueError("El archivo no trae ni sólidos ni superficies")
    if len(found) > MAX_BODIES:
        raise ValueError(f"El archivo trae {len(found)} cuerpos: como mucho {MAX_BODIES}")
    out = []
    for i, (s, name, color, tol, ok, fixed) in enumerate(found):
        progress(0.8 + 0.2 * i / len(found), "Guardar los cuerpos")
        ex = EX.exact(s, _free) if ok and data.get("exact", True) else None
        s = ex or s
        file = os.path.join(d, f"{i}.brep")
        if not BinTools.Write_s(s, file):
            raise ValueError("No se ha podido guardar el cuerpo")
        with open(file, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        box = O.Bnd_Box()
        O.BRepBndLib.AddOptimal_s(s, box, False, False)
        faces = [_sig(x) for x in O.subshapes(s, O.FACE)]
        free = _free(s)
        out.append({"file": os.path.basename(file), "sha256": sha, "name": name, "color": color, "tol": tol, "valid": ok,
                    "repaired": fixed, "exact": ex is not None, "free": len(free), "open": [_line(e) for e in free[:400]],
                    "volume": O.volume(s) if ok else None, "area": sum(f["area"] for f in faces), "faces": faces,
                    "kinds": dict(collections.Counter(f["kind"] for f in faces)),
                    "bbox": [O._xyz(box.CornerMin()), O._xyz(box.CornerMax())]})
    out.sort(key=lambda b: (not b["valid"], -(b["volume"] or b["area"])))
    return {"unit": unit.upper(), "bodies": out}


def _faces(data, d, progress) -> dict:
    """Las caras de un cuerpo guardado, para saber cuáles siguen igual al actualizarlo."""
    s = O.TopoDS_Shape()
    if not BinTools.Read_s(s, data["path"]) or s.IsNull():
        raise ValueError("El cuerpo importado no se puede leer")
    return {"faces": [_sig(x) for x in O.subshapes(s, O.FACE)]}


OPS = {"import": _import, "faces": _faces}


# ---------------------------------------------------------------------------------------------- archivos para las pruebas
def _samples(data, d, progress) -> dict:
    """STEP e IGES sintéticos: conjunto con nombres, colores y una copia girada; caras separadas `gap` mm; caja abierta."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert, BRepBuilderAPI_Transform
    from OCP.IGESControl import IGESControl_Writer
    from OCP.Quantity import Quantity_TOC_sRGB
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_StepModelType
    box = O.BRepPrimAPI_MakeBox(40.0, 30.0, 10.0).Shape()
    body = O.BRepAlgoAPI_Cut(box, O.BRepPrimAPI_MakeCylinder(O.gp_Ax2(O.gp_Pnt(20, 15, 0), O.gp_Dir(0, 0, 1)), 5, 10).Shape()).Shape()
    pin = O.BRepPrimAPI_MakeCylinder(3.0, 25.0).Shape()
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    st, ct = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    root = st.NewShape()
    TDataStd_Name.Set_s(root, TCollection_ExtendedString("Conjunto", True))
    t = O.gp_Trsf()
    t.SetRotation(O.gp_Ax1(O.gp_Pnt(0, 0, 0), O.gp_Dir(1, 0, 0)), 1.5707963267948966)
    move = O.gp_Trsf()
    move.SetTranslation(O.gp_Vec(100, 0, 0))
    for shape, name, color, places in ((body, "Tapa grande ñ", (1.0, 0.0, 0.0), [O.gp_Trsf()]),
                                       (pin, "Clavija", (0.0, 0.0, 1.0), [move, move.Multiplied(t)])):
        lb = st.AddShape(shape, False)
        TDataStd_Name.Set_s(lb, TCollection_ExtendedString(name, True))
        ct.SetColor(lb, Quantity_Color(*color, Quantity_TOC_sRGB), XCAFDoc_ColorType.XCAFDoc_ColorSurf)
        for p in places:
            st.AddComponent(root, lb, TopLoc_Location(p))
    st.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.SetColorMode(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    w.Write(os.path.join(d, "conjunto.step"))

    def iges(name, shapes):
        x = IGESControl_Writer("MM", 0)
        for y in shapes:
            x.AddShape(y)
        x.ComputeModel()
        x.Write(os.path.join(d, name))
    faces = O.subshapes(BRepBuilderAPI_NurbsConvert(body, True).Shape(), O.FACE)       # todo como B-spline
    iges("caras.igs", faces)
    iges("abierta.igs", faces[:-1])
    m = O.gp_Trsf()
    m.SetTranslation(O.gp_Vec(0, 0, float(data.get("gap", 0.005))))
    top = max(faces, key=lambda f: O.area(f)[1][2])
    iges("separada.igs", [BRepBuilderAPI_Transform(f, m, True).Shape() if f.IsSame(top) else f for f in faces])
    return {}


def _holes(data, d, progress) -> dict:
    """Pruebas: `chapa.step`, una chapa con n × n agujeros en una cara; `muchos.step`, `boxes` cuerpos sueltos."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    from OCP.TopoDS import TopoDS_Compound
    n = data["n"]
    face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 0, 6 * n, 0, 6 * n)
    for i in range(n * n):
        c = gp_Circ(gp_Ax2(gp_Pnt(3 + 6 * (i % n), 3 + 6 * (i // n), 0), gp_Dir(0, 0, -1)), 2)
        face.Add(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire())
    O.write_step([(BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, 0, 3)).Shape(), "Chapa")], os.path.join(d, "chapa.step"))
    many = TopoDS_Compound()
    BRep_Builder().MakeCompound(many)
    for i in range(data["boxes"]):
        BRep_Builder().Add(many, BRepPrimAPI_MakeBox(gp_Pnt(3 * i, 0, 0), 1, 1, 1).Shape())
    O.write_step([(many, "Muchos")], os.path.join(d, "muchos.step"))
    return {}


TEST_OPS = {"_samples": _samples, "_holes": _holes}
