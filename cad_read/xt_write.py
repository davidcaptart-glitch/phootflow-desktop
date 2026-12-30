"""Escribir piezas neutras (`occt_neutral`) en Parasolid XT de texto, `.x_t` (D-521, D-545).

Hecho con la «Parasolid XT Format Reference» publicada. La versión es un dato (`VERSIONS`, de la más antigua a la más nueva) y por defecto
va la primera: cuanto más antigua, más programas la abren. Hoy solo hay una, la 12.0, porque es la única que la referencia explica cómo
escribir a otros programas (y la que les pide). Una más nueva se añade cuando haya una pieza que la necesite y su documentación. En la cabecera firma PhootFlow: no se hace pasar por ningún otro programa. Que lo lea nuestro lector no demuestra que
lo abra otro programa: hasta probarlo en uno, el registro lo tiene apagado.
"""
from __future__ import annotations

import math

from .errors import CadError
from .xt import NULL
from .xt_schema import BASE

MM = 1000.0
VERSIONS = {"12.0": (1200000, "SCH_1200000_12006")}         # versión -> modelador y esquema de la cabecera
OLDEST = next(iter(VERSIONS))
_TYPE = {name: k for k, (name, _) in BASE.items()}
_PRE = ("**ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz".ljust(80, "*") + "\n"
        + "**PARASOLID !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~0123456789".ljust(80, "*") + "\n")
HALF = 500.0                                    # m: lo que cabe a cada lado del origen


def write(solids: list[dict], version: str = OLDEST) -> bytes:
    """El archivo entero, un cuerpo por sólido, en esa versión de Parasolid."""
    if version not in VERSIONS:
        raise CadError("no_version", f"Parasolid {version}")
    if not solids:
        raise CadError("no_solid")
    return File(solids).text(version)


def _m(p) -> tuple:
    out = tuple(x / MM for x in p)
    if not all(abs(x) <= HALF for x in out):
        raise CadError("too_big", "Parasolid admite hasta 500 m desde el origen")
    return out


def _unit(v) -> tuple:
    n = math.sqrt(sum(x * x for x in v))
    return tuple(x / n for x in v)


class File:
    def __init__(self, solids: list[dict]):
        self.nodes: list[tuple[str, dict, int]] = []       # el número de un nodo es su sitio en la lista + 1
        if len(solids) == 1:
            self.body(solids[0])
        else:
            root = self.new("POINTER_LIS_BLOCK", n_entries=len(solids))
            self.nodes[root - 1][1]["entries"] = [self.body(s) for s in solids]

    # ------------------------------------------------------------------------------------------------------- nodos
    def new(self, kind: str, **values) -> int:
        self.nodes.append((kind, values, 0))
        return len(self.nodes)

    def set(self, i: int, **values) -> None:
        self.nodes[i - 1][1].update(values)

    def get(self, i: int, field: str):
        return self.nodes[i - 1][1].get(field, 0)

    def ided(self, kind: str, **values) -> int:
        """Uno de los que llevan número propio dentro de su cuerpo."""
        self.ids += 1
        return self.new(kind, node_id=self.ids, **values)

    def _chain(self, items: list[int], ahead: str = "next", back: str = "previous") -> int:
        for a, b in zip(items, items[1:]):
            self.set(a, **{ahead: b})
            if back:
                self.set(b, **{back: a})
        return items[0] if items else 0

    # --------------------------------------------------------------------------------------------------- geometría
    def _geom(self, kind: str, table: list, owner: int, **values) -> int:
        i = self.ided(kind, owner=owner, sense="+", **values)
        table.append(i)
        return i

    def _uses(self, by: int, base: int) -> None:
        """`by` se apoya en `base`: la referencia pide que `base` lo apunte, en un corro."""
        i = self.new("GEOMETRIC_OWNER", owner=by, shared_geometry=base)
        ring = self.rings.setdefault(base, [])
        ring.append(i)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            self.set(a, next=b)
            self.set(b, previous=a)
        self.set(base, geometric_owner=ring[0])

    def curve(self, c: dict, owner: int) -> int:
        k = c["type"]
        if k == "line":
            return self._geom("LINE", self.curves, owner, pvec=_m(c["p"]), direction=_unit(c["d"]))
        if k in ("circle", "ellipse"):
            at = {"centre": _m(c["p"]), "normal": _unit(c["axis"]), "x_axis": _unit(c["x"])}
            if k == "circle":
                return self._geom("CIRCLE", self.curves, owner, **at, radius=c["r"] / MM)
            return self._geom("ELLIPSE", self.curves, owner, **at, major_radius=c["r"] / MM, minor_radius=c["r2"] / MM)
        if k == "bspline":
            return self._geom("B_CURVE", self.curves, owner, **self._spline(c, [_m(p) for p in c["poles"]]))
        raise CadError("unknown", f"curva {k}")

    def _spline(self, c: dict, poles: list) -> dict:
        w = c.get("weights")
        dim = len(poles[0]) + bool(w)
        flat = [x for n, p in enumerate(poles) for x in ((*(q * w[n] for q in p), w[n]) if w else p)]
        n = self.new("NURBS_CURVE", degree=c["degree"], n_vertices=len(poles), vertex_dim=dim, n_knots=len(c["knots"]), knot_type=1,
                     periodic=False, closed=math.dist(poles[0], poles[-1]) < 1e-8 and dim - bool(w) == 3, rational=bool(w), curve_form=1,
                     bspline_vertices=self.new("BSPLINE_VERTICES", vertices=flat), knot_mult=self.new("KNOT_MULT", mult=c["mults"]),
                     knots=self.new("KNOT_SET", knots=c["knots"]))
        return {"nurbs": n, "data": self.new("CURVE_DATA", self_int=1)}

    def surface(self, s: dict, owner: int) -> int:
        k = s["type"]

        def new(kind, **v):
            return self._geom(kind, self.surfaces, owner, **v)
        if k in ("plane", "cylinder", "cone", "sphere", "torus"):
            p, axis, x = _m(s["p"]), _unit(s["axis"]), _unit(s["x"])
            if k == "plane":
                return new("PLANE", pvec=p, normal=axis, x_axis=x)
            if k == "cylinder":
                return new("CYLINDER", pvec=p, axis=axis, x_axis=x, radius=s["r"] / MM)
            if k == "cone":
                return new("CONE", pvec=p, axis=axis, x_axis=x, radius=s["r"] / MM, sin_half_angle=s["sin"], cos_half_angle=s["cos"])
            if k == "sphere":
                return new("SPHERE", centre=p, axis=axis, x_axis=x, radius=s["r"] / MM)
            return new("TORUS", centre=p, axis=axis, x_axis=x, major_radius=s["r"] / MM, minor_radius=s["r2"] / MM)
        if k == "bspline":
            return new("B_SURFACE", nurbs=self._net(s))
        if k in ("extrusion", "revolution"):
            c = self.curve(s["curve"], self.at)
            if k == "extrusion":
                i = new("SWEPT_SURF", section=c, sweep=_unit(s["d"]))
            else:
                i = new("SPUN_SURF", profile=c, base=_m(s["p"]), axis=_unit(s["axis"]))
            self._uses(i, c)
            return i
        if k == "offset":
            i = new("OFFSET_SURF", check="?", true_offset=True, offset=s["d"] / MM)
            base = self.surface(s["base"], self.at)
            self.set(i, surface=base)
            self._uses(i, base)
            return i
        raise CadError("unknown", f"superficie {k}")

    def _net(self, s: dict) -> int:
        net, w = [[_m(p) for p in row] for row in s["poles"]], s.get("weights")
        flat = [x for i, row in enumerate(net) for j, p in enumerate(row)
                for x in ((*(q * w[i][j] for q in p), w[i][j]) if w else p)]

        def same(a, b):
            return all(math.dist(p, q) < 1e-8 for p, q in zip(a, b))
        return self.new("NURBS_SURF", u_periodic=False, v_periodic=False, u_degree=s["udegree"], v_degree=s["vdegree"], n_u_vertices=len(net),
                        n_v_vertices=len(net[0]), u_knot_type=1, v_knot_type=1, n_u_knots=len(s["uknots"]), n_v_knots=len(s["vknots"]),
                        rational=bool(w), u_closed=same(net[0], net[-1]), v_closed=same([r[0] for r in net], [r[-1] for r in net]),
                        surface_form=1, vertex_dim=3 + bool(w), bspline_vertices=self.new("BSPLINE_VERTICES", vertices=flat),
                        u_knot_mult=self.new("KNOT_MULT", mult=s["umults"]), v_knot_mult=self.new("KNOT_MULT", mult=s["vmults"]),
                        u_knots=self.new("KNOT_SET", knots=s["uknots"]), v_knots=self.new("KNOT_SET", knots=s["vknots"]))

    def _trim(self, base: int, owner: int, a, b, lo: float, hi: float) -> int:
        i = self._geom("TRIMMED_CURVE", self.curves, owner, basis_curve=base, point_1=a, point_2=b, parm_1=lo, parm_2=hi)
        self._uses(i, base)
        return i

    # ------------------------------------------------------------------------------------------------------- cuerpo
    def body(self, s: dict) -> int:
        self.ids, self.surfaces, self.curves, self.rings = 0, [], [], {}
        b = self.at = self.new("BODY", res_size=1000.0, res_linear=1e-8, state=1, body_type=1, nom_geom_state=1)
        vs = [self.ided("VERTEX", tolerance=_loose(v["tol"]), owner=b) for v in s["vertices"]]
        ps = [self.ided("POINT", pvec=_m(v["p"]), owner=i) for v, i in zip(s["vertices"], vs)]
        for v, p in zip(vs, ps):
            self.set(v, point=p)
        es = [self.ided("EDGE", tolerance=_loose(e["tol"]), owner=b) for e in s["edges"]]
        for e, i in zip(s["edges"], es):
            if not e["tol"]:
                self.set(i, curve=self._edge_curve(e, i, s["vertices"]))
        fins: dict[int, dict[bool, int]] = {i: {} for i in es}
        at = {v: [] for v in vs}
        shells: dict[int, list[int]] = {}
        for f in s["faces"]:
            i = self.ided("FACE", tolerance=NULL, sense="-" if f["flip"] else "+")
            shells.setdefault(f["shell"], []).append(i)
            surface = self.surface(f["surface"], i)
            self.set(i, surface=surface)
            loops = []
            for a, q in enumerate(f["loops"]):
                lp = self.ided("LOOP", face=i)
                loops.append(lp)
                if isinstance(q, dict):
                    n = self.new("FIN", loop=lp, vertex=vs[q["vertex"]], sense="+")
                    self.set(n, forward=n, backward=n)
                    at[vs[q["vertex"]]].append(n)
                    self.set(lp, fin=n)
                    continue
                ring = []
                for k, (e, ahead) in enumerate(q):
                    end = s["edges"][e]["b" if ahead else "a"]
                    n = self.new("FIN", loop=lp, edge=es[e], sense="+" if ahead else "-", vertex=0 if end is None else vs[end])
                    if end is not None:
                        at[vs[end]].append(n)
                    if s["edges"][e]["tol"]:
                        self.set(n, curve=self._on(f["uv"][f"{a},{k}"], surface, f["surface"], n))
                    fins[es[e]][ahead] = n
                    ring.append(n)
                for n, m in zip(ring, ring[1:] + ring[:1]):
                    self.set(n, forward=m)
                    self.set(m, backward=n)
                self.set(lp, fin=ring[0])
            self.set(i, loop=self._chain(loops, back=""))
        for e, two in fins.items():
            if len(two) != 2:
                raise CadError("mismatch", "una arista no separa dos caras")
            self.set(e, fin=two[True])
            self.set(two[True], other=two[False])
            self.set(two[False], other=two[True])
        for v, q in at.items():
            self.set(v, fin=self._chain(q, "next_at_vx", ""))
        solid = self.ided("REGION", body=b, type="S")
        inner, voids = [], []
        for k in sorted(shells):                            # el vacío de fuera, primero; cada hueco cerrado es otro vacío
            void = self.ided("REGION", body=b, type="V")
            front = self.ided("SHELL", region=void, front_face=shells[k][0])
            back = self.ided("SHELL", region=solid, body=b, face=shells[k][0])
            self.set(void, shell=front)
            voids.append(void)
            inner.append(back)
            self._chain(shells[k])
            self._chain(shells[k], "next_front", "previous_front")
            for i in shells[k]:
                self.set(i, shell=back, front_shell=front)
        self.set(solid, shell=self._chain(inner, back=""))
        self.set(b, shell=inner[0], region=self._chain([voids[0], solid, *voids[1:]]), edge=self._chain(es), vertex=self._chain(vs),
                 boundary_surface=self._chain(self.surfaces), boundary_curve=self._chain(self.curves), boundary_point=self._chain(ps),
                 highest_node_id=self.ids)
        return b

    def _edge_curve(self, e: dict, owner: int, vertices: list) -> int:
        """La curva de una arista exacta. Si algún extremo lleva holgura, la referencia pide el trozo que se usa."""
        c = e["curve"]
        if e["a"] is None or not (vertices[e["a"]]["tol"] or vertices[e["b"]]["tol"]):
            return self.curve(c, owner)
        base = self.curve(c, self.at)
        lo, hi = e["range"] if c["type"] != "bspline" else (c["knots"][0], c["knots"][-1])
        if c["type"] == "line":
            lo, hi = lo / MM, hi / MM
        elif c["type"] != "bspline":
            turn = math.floor(lo / math.tau) * math.tau
            lo, hi = lo - turn, hi - turn
        return self._trim(base, owner, _at(c, lo), _at(c, hi), lo, hi)

    def _on(self, c: dict, surface: int, s: dict, fin: int) -> int:
        """La curva de una arista con holgura en una de sus caras: dibujada en los parámetros de la superficie y en el sentido del contorno."""
        flat = self.new("B_CURVE", node_id=0, sense="+", **self._spline(c, c["poles"]))
        base = self._geom("SP_CURVE", self.curves, self.at, surface=surface, b_curve=flat, tolerance_to_original=NULL)
        self._uses(base, surface)
        lo, hi = c["knots"][0], c["knots"][-1]
        a, b = (_m(p) for p in _on_surface(s, [c["poles"][0], c["poles"][-1]]))
        return self._trim(base, fin, a, b, lo, hi)

    # -------------------------------------------------------------------------------------------------------- texto
    def text(self, version: str = OLDEST) -> bytes:
        number, schema = VERSIONS[version]
        head = (_PRE + "**PART1;MC=unknown;OS=unknown;FRU=PhootFlow_XT_writer;APPL=PhootFlow;\nFORMAT=text;GUISE=transmit;\n"
                + f"**PART2;SCH={schema};USFLD_SIZE=0;\n**PART3;\n" + "**END_OF_HEADER".ljust(80, "*") + "\n")
        made = f": TRANSMIT FILE created by modeller version {number}"
        out = [f"T{len(made)} {made}{len(schema)} {schema}0 "]
        for i, (kind, values, _) in enumerate(self.nodes, 1):
            fields = BASE[_TYPE[kind]][1]
            row = [f"{_TYPE[kind]} "]
            if fields[-1][2] < 0:
                row.append(f"{len(values[fields[-1][0]])} ")
            row.append(f"{i} ")
            for name, t, n in fields:
                v = values.get(name, _EMPTY[t])
                row += [_put(t, q) for q in (v if n < 0 else [v] if not n else v if isinstance(v, list) else [v] * n)]
            out.append("".join(row))
        out.append("1 0 ")
        return (head + _lines("".join(out))).encode("ascii")


def _on_surface(s: dict, uv: list) -> list:
    """Los puntos de una superficie neutra en unos parámetros de Parasolid, en mm."""
    import numpy as np

    from . import geom as G
    from .brep import _uv_scale
    base, d = (s["base"], s["d"]) if s["type"] == "offset" else (s, 0.0)
    q = np.array(uv, float) * _uv_scale(base)
    if not d:
        return G.surface_points(base, q).tolist()
    if base["type"] not in G.FREE:
        raise CadError("unknown", "una arista con holgura sobre una superficie desplazada")
    j = G.jet(base, q)
    return (j[0, 0] + d * G.unit(np.cross(j[1, 0], j[0, 1]))).tolist()


_EMPTY = {"p": 0, "d": 0, "u": 0, "n": 0, "f": NULL, "v": None, "c": "?", "l": False}


def _loose(tol: float) -> float:
    return tol / MM if tol else NULL


def _put(t: str, v) -> str:
    if t == "c":
        return v
    if t == "l":
        return "T" if v else "F"
    if t == "f":
        return _real(v)
    if t == "v":
        return "?" if v is None else "".join(map(_real, v))
    return f"{int(v)} "


def _real(x: float) -> str:
    if x == NULL:
        return "?"
    if not math.isfinite(x):
        raise CadError("mismatch", "un número sin sentido")
    s = repr(float(x) + 0.0)
    return (s.removesuffix(".0")) + " "


def _lines(s: str) -> str:
    """En renglones de 80. Al leer se quitan los espacios del final de cada uno: ninguno puede acabar en uno que haga falta."""
    out, p = [], 0
    while p < len(s):
        q = min(p + 80, len(s))
        while q < len(s) and s[q - 1] == " ":
            q -= 1
        out.append(s[p:q])
        p = q
    return "\n".join(out) + "\n"


def _at(c: dict, t: float) -> tuple:
    """El punto de una curva neutra, en metros."""
    if c["type"] == "line":
        return tuple(p / MM + t * d for p, d in zip(c["p"], _unit(c["d"])))
    if c["type"] == "bspline":                              # se recortó al trozo que se usa: sus extremos son sus polos
        return _m(c["poles"][0 if t == c["knots"][0] else -1])
    a, x = _unit(c["axis"]), _unit(c["x"])
    y = (a[1] * x[2] - a[2] * x[1], a[2] * x[0] - a[0] * x[2], a[0] * x[1] - a[1] * x[0])
    r, r2 = c["r"], c.get("r2", c["r"])
    return _m([p + r * math.cos(t) * i + r2 * math.sin(t) * j for p, i, j in zip(c["p"], x, y)])
