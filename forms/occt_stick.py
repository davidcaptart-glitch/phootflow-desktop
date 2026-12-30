"""Añadir una forma o una copia de otro diseño encima de una cara (`forms.stick`), con OCCT. Solo se importa dentro del proceso del motor."""
from __future__ import annotations

import hashlib
import json
import math
import os

from OCP.BinTools import BinTools
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus
from OCP.TopAbs import TopAbs_ShapeEnum
from OCP.TopoDS import TopoDS, TopoDS_Shape
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from . import occt_gems as OG
from . import occt_ops as O
from . import stick as ST

HOME = {"p": (0.0, 0.0, 0.0), "n": (0.0, 0.0, 1.0), "x": (1.0, 0.0, 0.0)}


def _flat(kind: str, size: float, high: float) -> O.Body:
    """Una forma plana, con el canto de arriba matado."""
    if kind == "pyramid":
        mk = BRepOffsetAPI_ThruSections(True, True, 1e-6)
        for k, z in ((1.0, 0.0), (0.06, high)):
            mk.AddWire(_poly([(x * size * k, y * size * k) for x, y in ST.outline(kind)], z))
        mk.Build()
        return O.Body(mk.Shape())
    base = O.Body(BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(_poly([(x * size, y * size) for x, y in ST.outline(kind)], 0.0)).Face(), gp_Vec(0, 0, high)).Shape())
    if kind in ("star", "cross", "leaf"):                      # con pocos lados el bisel sale siempre; en una curva hecha de lados cortos, no hace falta
        mk = BRepFilletAPI_MakeChamfer(base.shape)
        for e, _i, _j in base.edges():
            (a, b) = (O._xyz(O.BRep_Tool.Pnt_s(v)) for v in (O.TopExp.FirstVertex_s(e), O.TopExp.LastVertex_s(e)))
            if abs(a[2] - high) < 1e-9 and abs(b[2] - high) < 1e-9:
                mk.Add(0.05 * size, e)
        try:
            mk.Build()
            if mk.IsDone() and O.valid(mk.Shape()):
                return O.Body(mk.Shape())
        except Exception:                                      # noqa: BLE001 - sin bisel también vale
            pass
    return base


def _poly(pts: list, z: float):
    po = BRepBuilderAPI_MakePolygon()
    for x, y in pts:
        po.Add(gp_Pnt(x, y, z))
    po.Close()
    return po.Wire()


def _shape(s: dict, size: float) -> tuple[O.Body, float]:
    """(la forma apoyada en el suelo y centrada, su alto)."""
    kind, r = s["shape"], size / 2
    if kind == "own":
        return _own(s["path"], size)
    if kind == "ball":
        return O.Body(BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, r), r).Shape()), size
    if kind == "dome":
        return O.Body(BRepPrimAPI_MakeSphere(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), r, 0.0, math.pi / 2).Shape()), r
    if kind == "ring":
        q = 0.12 * size
        return O.Body(BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(0, 0, q), gp_Dir(0, 0, 1)), r - q, q).Shape()), 2 * q
    if kind in ("bar", "drop"):                                # tumbadas: giradas alrededor de su largo
        lying = {"p": (0.0, 0.0, 0.0), "n": (1.0, 0.0, 0.0), "x": (0.0, 1.0, 0.0)}
        q = (0.125 if kind == "bar" else 0.275) * size
        if kind == "bar":
            b = OG._turned(lying, OG._pin(q, q - r, r - q))
        else:                                                  # la gota: media bola y una punta tangente
            c, tip = -r + q, r
            a = math.asin(q / (tip - c))
            t = (q * math.cos(a), c + q * math.sin(a))
            b = OG._turned(lying, [{"id": "a", "kind": "circle", "c": (0.0, c), "r": q, "a": (0.0, c - q), "b": t, "fwd": True},
                                   {"id": "b", "kind": "line", "a": t, "b": (0.0, tip), "fwd": True}, {"id": "c", "kind": "line", "a": (0.0, tip), "b": (0.0, c - q), "fwd": True}])
        return _to(b, (0, 0, q), (1, 0, 0), (0, 0, 1)), 2 * q
    high = ST.SHAPES[kind][2] * size
    if kind == "disc":
        loop = [(0.0, 0.0), (r, 0.0), (r, high * 0.7), (r - high * 0.3, high), (0.0, high)]
        return OG._turned(HOME, loop), high
    return _flat(kind, size, high), high


def _own(path: str, size: float) -> tuple[O.Body, float]:
    s = TopoDS_Shape()
    if not BinTools.Read_s(s, path) or s.IsNull():
        raise O.Lost("La copia de ese diseño no se puede leer")
    lo, hi = _box(s)
    k = size / max(b - a for a, b in zip(lo, hi))
    t = gp_Trsf()
    t.SetScale(gp_Pnt(0, 0, 0), k)
    u = gp_Trsf()
    u.SetTranslation(gp_Vec(-(lo[0] + hi[0]) / 2 * k, -(lo[1] + hi[1]) / 2 * k, -lo[2] * k))
    return O.Body(BRepBuilderAPI_Transform(s, u.Multiplied(t), True).Shape()), (hi[2] - lo[2]) * k


def _box(s) -> tuple[tuple, tuple]:
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(s, b, False, False)
    return O._xyz(b.CornerMin()), O._xyz(b.CornerMax())


def _to(b: O.Body, o, x, z) -> O.Body:
    """El mismo cuerpo, con el suelo en `o`, su largo hacia `x` y de pie hacia `z`."""
    y, t = OG._cross(z, x), gp_Trsf()
    t.SetValues(x[0], y[0], z[0], o[0], x[1], y[1], z[1], o[1], x[2], y[2], z[2], o[2])
    return O.Body(BRepBuilderAPI_Transform(b.shape, t, True).Shape())


def _spots(skin, s: dict) -> list[dict]:
    """Dónde va cada una: {"p", "n", "x", "w"}."""
    like = {"sizes": s["sizes"], "stone": {"long": 1.0, "cut": "brilliant"}, "turn": False, "gap": s["gap"], "start": s["p"], "d": s["d"]}
    if s["round"]:
        try:
            return OG._lap(skin, like)[0]
        except ValueError as e:
            if str(e) != "abierta":
                raise
            return OG._ends(skin, like, [])
    try:
        return OG._walk(skin, like)
    except ValueError as e:
        raise ValueError("Ese sitio se sale de la cara: toca más adentro" if str(e) == "fuera" else str(e)) from None


def _rope(skin, s: dict) -> list[O.Body]:
    """Un cordón: tramos inclinados, uno tras otro, que siguen la cara `size` mm desde el centro (o toda la vuelta)."""
    thick = max(0.5, min(1.6, 0.12 * s["sizes"][0]))
    step = 0.55 * thick
    if s["round"]:
        at = _spots(skin, {**s, "sizes": [step], "gap": 0.0})
    else:
        n = int(s["sizes"][0] / step / 2)
        if 2 * n + 1 > ST.MANY:
            raise ValueError("Ese cordón es demasiado largo: hazlo más corto, o de toda la vuelta")
        p, m = skin.at(s["p"])
        d = OG._flat(s["d"], m)
        at = [{"p": p, "n": m, "x": d}]
        for way in (1, -1):
            q, e = p, tuple(way * v for v in d)
            for _ in range(n):
                try:
                    q, k, e = OG._go(skin, q, e, step)
                except ValueError:                             # se acaba la cara: hasta ahí
                    break
                at.append({"p": q, "n": k, "x": tuple(way * v for v in e)})
    out, r, a = [], thick / 2 + s["polish"], math.radians(38)
    for g in at:
        y = OG._cross(g["n"], g["x"])
        way = tuple(math.cos(a) * u + math.sin(a) * v for u, v in zip(g["x"], y))
        o = tuple(c + (thick / 2 - min(s["sink"], 0.7 * thick)) * v for c, v in zip(g["p"], g["n"]))
        out.append(OG._turned({"p": o, "n": way, "x": g["n"]}, OG._pin(r * 0.72, -0.45 * thick, 0.45 * thick)))
    return out


def op_stick(st, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza donde añadirlo")
    skin = OG.Skin(st.body.faces()[O.find_faces(st.body, st.kin, s["face"])[0]][0])
    out, spots, c, z = [], [], math.cos(math.radians(s["turn"])), math.sin(math.radians(s["turn"]))
    if s["shape"] == "rope":
        out = _rope(skin, s)
    else:
        spots = _spots(skin, s)
        for g in spots:
            size = g["w"] + 2 * s["polish"]
            b, _high = _shape(s, size)
            y = OG._cross(g["n"], g["x"])
            x = tuple(c * u + z * v for u, v in zip(g["x"], y))
            sink = s["sink"] * g["w"] / s["sizes"][0] + s["polish"]
            out.append(_to(b, tuple(p - sink * n for p, n in zip(g["p"], g["n"])), x, g["n"]))
    if s["both"]:
        t = gp_Trsf()
        t.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))
        out += [O.Body(BRepBuilderAPI_Transform(b.shape, t, True).Shape()) for b in out]
    before = len(O.subshapes(st.body.shape, O.SOLID))
    was = OG._rough(st.body.shape)
    try:
        OG._put(st, s["id"], "add", OG._named(out, s["id"], "more"))
    except ValueError:
        raise ValueError("No llega a unirse a la pieza y quedaría suelto: húndelo un poco más, o muévelo") from None
    got = OG._rough(st.body.shape) - was
    if got < 1e-4:
        raise ValueError("Queda entero dentro del metal: no se vería. Húndelo menos")
    st.sticks[s["id"]] = {"body": st.focus, "count": len(out), "solids": before, "metal": got}


# ------------------------------------------------------------------ una malla de SCULPT o de un archivo, hecha cuerpo
def solidify(data, d, progress) -> dict:
    """{"path": JSON con pos y tri} → un sólido de caras planas en `cuerpo.brep`, con su huella. `ValueError` si no cierra."""
    with open(data["path"], encoding="utf-8") as f:
        m = json.load(f)
    pos, sew = [gp_Pnt(*p) for p in m["pos"]], BRepBuilderAPI_Sewing(1e-6)
    for n, (a, b, c) in enumerate(m["tri"]):
        po = BRepBuilderAPI_MakePolygon(pos[a], pos[b], pos[c], True)
        f = BRepBuilderAPI_MakeFace(po.Wire(), True)
        if f.IsDone():
            sew.Add(f.Face())
        if n % 500 == 0:
            progress(0.5 * n / len(m["tri"]), "Pasarlo a sólido")
            O.RU.tick()
    sew.Perform()
    mk = [BRepBuilderAPI_MakeSolid(TopoDS.Shell(x)).Solid() for x in O.subshapes(sew.SewedShape(), TopAbs_ShapeEnum.TopAbs_SHELL)]
    good = [x if O.volume(x) > 0 else x.Reversed() for x in mk if O.valid(x) and abs(O.volume(x)) > 1e-9]
    if not good or sew.NbFreeEdges():
        raise ValueError("Esa figura no queda cerrada y no se puede hacer de metal: ciérrala en SCULPT")
    return save(max(good, key=O.volume), d)


def solid_of(data, d, progress) -> dict:
    """El cuerpo de una pieza de FORMS ya hecha (`steps`), en `cuerpo.brep`."""
    st, failed, _m = O.run(data["steps"], progress)
    if failed or st.body is None:
        raise ValueError("Esa pieza de FORMS tiene algo sin resolver: ábrela y arréglala antes de traerla")
    return save(max(O.subshapes(st.body.shape, O.SOLID), key=O.volume), d)


def save(shape, d: str) -> dict:
    path = os.path.join(d, "cuerpo.brep")
    if not BinTools.Write_s(shape, path):
        raise ValueError("No se ha podido guardar la copia")
    with open(path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    lo, hi = _box(shape)
    return {"file": "cuerpo.brep", "dir": d, "sha256": sha, "bbox": [lo, hi], "valid": True, "faces": len(O.Body(shape).names)}


OPS = {"solidify": solidify, "solid_of": solid_of}
