"""Una forma que se estira, en OCCT (`forms.doc`, operación `free`; la malla, en `forms.subd`): cose sus superficies y la deja abierta, maciza o con grosor. Solo en el
proceso del motor. Nada se da por bueno porque OCCT diga que es válido: se compara con lo que se ve, contado aparte (`expect`)."""
from __future__ import annotations

from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeFilling
from OCP.BRepTools import BRepTools
from OCP.Bnd import Bnd_Box
from OCP.collections import Array1_double, Array1_int, Array2_gp_Pnt
from OCP.Geom import Geom_BSplineSurface
from OCP.GeomAbs import GeomAbs_Shape
from OCP.gp import gp_Pnt
from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
from OCP.TopAbs import TopAbs_ShapeEnum
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import occt_reuse as RU

SEW = 1e-4                       # mm: lo que se cierra entre dos superficies vecinas
NEAR = 0.012                     # lo que puede diferir de lo que se ve (que es a caras planas)
SHELL = TopAbs_ShapeEnum.TopAbs_SHELL
WIRE = TopAbs_ShapeEnum.TopAbs_WIRE


def _knots(n: int):
    """(grado, nudos, veces) de `n` polos seguidos: cúbica con un tramo por unidad; con dos, una recta."""
    g = min(3, n - 1)
    k, m = Array1_double(1, n - g + 1), Array1_int(1, n - g + 1)
    for i in range(1, n - g + 2):
        k.SetValue(i, float(i - 1))
        m.SetValue(i, g + 1 if i in (1, n - g + 1) else 1)
    return g, k, m


def _surface(poles: list):
    a = Array2_gp_Pnt(1, len(poles), 1, len(poles[0]))
    for i, row in enumerate(poles, 1):
        for j, p in enumerate(row, 1):
            a.SetValue(i, j, gp_Pnt(*p))
    (gu, ku, mu), (gv, kv, mv) = _knots(len(poles)), _knots(len(poles[0]))
    return Geom_BSplineSurface(a, ku, kv, mu, mv, gu, gv)


def _faces(patches: list) -> list:
    return [BRepBuilderAPI_MakeFace(_surface(p), 1e-6).Face() for p in patches]


def _sewn(faces: list, tol: float = SEW):
    """(la piel, [cada cara de las de partida como queda en ella])."""
    sew = BRepBuilderAPI_Sewing(tol)
    for f in faces:
        sew.Add(f)
    sew.Perform()
    got = O.subshapes(sew.SewedShape(), SHELL)
    if len(got) != 1:
        raise ValueError("OCCT no ha podido unir las superficies de la forma")
    return TopoDS.Shell(got[0]), [sew.ModifiedSubShape(f) for f in faces]


def rims(shell) -> list:
    """Los bordes abiertos: un contorno cada uno."""
    return O.subshapes(ShapeAnalysis_FreeBounds(shell, SEW, False, False).GetClosedWires(), WIRE)


def _solid(shell):
    s = BRepBuilderAPI_MakeSolid(TopoDS.Shell(shell)).Solid()
    return TopoDS.Solid(s.Reversed()) if O.volume(s, 1e-2) < 0 else s


def _lid(wire):
    """La tapa de una boca: plana si lo es; si no, tensa entre sus bordes."""
    mk = BRepBuilderAPI_MakeFace(TopoDS.Wire(wire), True)
    if mk.IsDone():
        return mk.Face()
    fill = BRepOffsetAPI_MakeFilling()
    for e in O.subshapes(wire, O.EDGE):
        fill.Add(TopoDS.Edge(e), GeomAbs_Shape.GeomAbs_C0)
    fill.Build()
    if not fill.IsDone():
        raise ValueError("No se ha podido tapar esta boca")
    return TopoDS.Face(O.subshapes(fill.Shape(), O.FACE)[0])


def op_free(st: O.State, s: dict) -> None:
    fid, want = s["id"], s["expect"]
    faces = _faces(s["patches"])
    shell, now = _sewn(faces)
    names = [(f, [f"{fid}/skin/q{i}"]) for i, f in enumerate(now)]
    open_ = rims(shell)
    if len(open_) != want["rims"] or abs(O.area(shell)[0] / want["area"] - 1) > NEAR:
        raise ValueError("La forma no ha quedado bien cosida: deshaz el último tirón")
    way = s["finish"]
    if not way:
        if open_:
            b = Open(shell, names)
        else:                                                  # una bola ya encierra: es maciza sin pedirlo
            b = O.Body(_solid(shell), names)
        st.body = _alone(st, b) if open_ else O._join(st, b, s["op"], fid)
        return
    if way == "solid":
        if open_:
            lids = [_lid(w) for w in open_]
            whole, now = _sewn([*now, *lids], 1e-3)
            names = [(f, [f"{fid}/skin/q{i}"] if i < len(faces) else [f"{fid}/lid/{i - len(faces)}"]) for i, f in enumerate(now)]
            shell = whole
            if rims(shell):
                raise ValueError("No se ha podido cerrar: queda un hueco en el borde")
        b = O.Body(_solid(shell), names)
        _check(b, want["volume"])
    else:
        b = _wall(fid, now, s, not open_)
        _check(b, want["volume"])
    st.body = O._join(st, b, s["op"], fid)


def _alone(st: O.State, b: O.Body) -> O.Body:
    if st.body is not None:
        raise ValueError("Está abierta: hazla maciza o dale grosor antes de sumarla o cortarla")
    return b


class Open(O.Body):
    """Una piel sin cerrar: no tiene volumen, y casi nada se puede hacer con ella hasta cerrarla."""
    open = True

    def volume(self) -> float:
        return 0.0

    def ok(self, old=None) -> bool:
        if self._ok is None:
            self._ok = O.valid(self.shape)
        return self._ok


def _check(b: O.Body, want: float) -> None:
    if len(O.subshapes(b.shape, O.SOLID)) != 1 or not b.ok():
        raise ValueError("No ha salido una pieza cerrada: afloja la curva más cerrada o prueba otro grosor")
    if abs(b.volume() - want) > NEAR * abs(want) + 1e-6:
        raise ValueError("Lo calculado no coincide con lo que se ve, así que no se da por bueno: prueba otro grosor o afloja la curva más cerrada")


def _whole(f):
    """La superficie de una cara de forma libre sin recortar, o None."""
    seen = RU.about(f)
    if "whole" not in seen:
        s = BRep_Tool.Surface_s(f)
        got = None
        if s.DynamicType().Name() == "Geom_BSplineSurface" and len(O.subshapes(f, O.EDGE)) == 4:
            lim, cut = s.Bounds(), BRepTools.UVBounds_s(f)
            if all(abs(a - b) < 1e-6 for a, b in zip(lim, cut)):
                a, b, c, d = lim
                net = [(a + (b - a) * i / 4, c + (d - c) * j / 4) for i in range(5) for j in range(5)]
                got = (s, lim, [(u, v, *O._xyz(s.Value(u, v))) for u, v in net])
        seen["whole"] = got
    return seen["whole"]


def bounds(shape, faces: list) -> Bnd_Box:
    """La caja justa. A OCCT le cuesta segundos con una forma de cien trozos: aquí se mira cada uno por encima y se afina solo donde está el tope de cada lado."""
    box, mine, rest = Bnd_Box(), [], []
    for f in faces:
        got = _whole(TopoDS.Face(f))
        (mine if got else rest).append(got or f)
    if len(mine) < len(faces) / 3:
        BRepBndLib.AddOptimal_s(shape, box, False, False)
        return box
    for f in rest:
        BRepBndLib.AddOptimal_s(f, box, False, False)
    for k in range(3):
        for way in (1, -1):
            best = sorted(((max(p[2 + k] * way for p in pts), i) for i, (_s, _l, pts) in enumerate(mine)), reverse=True)[:4]
            for _v, i in best:
                s, (a, b, c, d), pts = mine[i]
                u, v = max(pts, key=lambda p: p[2 + k] * way)[:2]
                du, dv, top = (b - a) / 4, (d - c) / 4, s.Value(u, v)
                while du > (b - a) * 1e-5:                     # de donde está, al mejor de alrededor; si ninguno lo es, más cerca
                    near = [(min(max(u + x * du, a), b), min(max(v + y * dv, c), d)) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
                    p, at = max(((s.Value(*q), q) for q in near), key=lambda x: O._xyz(x[0])[k] * way)
                    if (O._xyz(p)[k] - O._xyz(top)[k]) * way > 1e-9:
                        top, (u, v) = p, at
                    else:
                        du, dv = du / 2, dv / 2
                box.Add(top)
    return box


def _wall(fid: str, now: list, s: dict, closed: bool) -> O.Body:
    """La piel, la de dentro (`forms.subd.wall`) y el canto de cada boca. Con superficies normales y no desfasadas: a OCCT le cuestan veinte veces menos y al
    exportar las entiende cualquiera."""
    other, rim = _faces(s["inner"]), _faces(s["rims"])
    tag = [*([f"{fid}/skin/q{i}"] for i in range(len(now))), *([f"{fid}/in/{fid}/skin/q{i}"] for i in range(len(now))), *([f"{fid}/rim/{i}"] for i in range(len(rim)))]
    if not closed:
        shell, done = _sewn([*now, *other, *rim])
        if rims(shell):
            raise ValueError("No se ha podido cerrar el canto: prueba otro grosor")
        return O.Body(_solid(shell), list(zip(done, tag)))
    inner, back = _sewn(other)
    skin, front = _sewn(now)
    big, small = _solid(inner if s["out"] else skin), _solid(skin if s["out"] else inner)
    mk = BRepBuilderAPI_MakeSolid(TopoDS.Shell(O.subshapes(big, SHELL)[0]))
    mk.Add(TopoDS.Shell(O.subshapes(small, SHELL)[0].Reversed()))
    return O.Body(mk.Solid(), list(zip([*front, *back], tag)))
