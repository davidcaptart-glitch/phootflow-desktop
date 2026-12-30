"""De los nodos XT a una pieza neutra (JSON, en mm): sólidos con sus caras, contornos, aristas y vértices.

- `solids(archivo)` → lista de {faces, edges, vertices, approx}. Una cara: `surface`, `flip` (su normal va contra la natural
  de la superficie) y `loops` = listas de [arista, va en su sentido]; un contorno de un solo punto, `{"vertex": n}`.
- Una arista: `curve`, `flip` (va contra la curva), `a` y `b` (vértices, o None si da la vuelta entera) y `tol`.
- Lo que el archivo solo describe (el cruce de dos superficies, un redondeo de bola) se pasa a B-spline con puntos llevados a
  las superficies de verdad, y el error medido queda en `tol` y en `approx`.
Lo que no se sabe leer es un `CadError("unknown")`: nunca una cara de menos.
"""
from __future__ import annotations

import numpy as np

from . import geom as G
from . import seam
from .errors import CadError, check, untrusted
from .xt import NULL

MM = 1000.0                             # XT va en metros
TOL = 1e-5                              # mm: la precisión con que guarda el archivo sus puntos (1e-8 m)
FIT = 2e-4                              # mm: lo más que se admite de error al pasar algo a B-spline
NEAR = 5e-3                             # mm: lo más que un punto de cruce del archivo puede estar fuera de sus superficies
MAX_FACES = 200_000
MAX_FIT = 800                           # puntos de una B-spline afinada


def _mm(v) -> list:
    return [x * MM for x in v]


def _sign(n) -> bool:
    """True si el nodo va al revés."""
    if n["sense"] not in "+-":
        raise CadError("damaged", f"sentido de {n.kind}")
    return n["sense"] == "-"


class _Geo:
    """Superficies y curvas del archivo, cada una traducida una vez."""

    def __init__(self, x):
        self.x, self.s, self.c, self.busy = x, {}, {}, set()
        self.approx: dict[int, float] = {}

    def _once(self, table: dict, i: int, make):
        check()
        if i in table:
            return table[i]
        n = self.x.get(i)
        if n is None:
            raise CadError("damaged", "falta una superficie o una curva")
        if i in self.busy:
            raise CadError("damaged", "geometría que se apoya en sí misma")
        self.busy.add(i)
        try:
            out = table[i] = make(n)
        finally:
            self.busy.discard(i)
        return out

    # ------------------------------------------------------------------------------------------- superficies
    def surface(self, i: int) -> dict:
        return self._once(self.s, i, self._surface)

    def _surface(self, n) -> dict:
        k = n.kind
        if k == "PLANE":
            return {"type": "plane", "p": _mm(n["pvec"]), "axis": list(n["normal"]), "x": list(n["x_axis"])}
        if k == "CYLINDER":
            return {"type": "cylinder", "p": _mm(n["pvec"]), "axis": list(n["axis"]), "x": list(n["x_axis"]), "r": n["radius"] * MM}
        if k == "CONE":
            return {"type": "cone", "p": _mm(n["pvec"]), "axis": list(n["axis"]), "x": list(n["x_axis"]), "r": n["radius"] * MM,
                    "sin": n["sin_half_angle"], "cos": n["cos_half_angle"]}
        if k == "SPHERE":
            return {"type": "sphere", "p": _mm(n["centre"]), "axis": list(n["axis"]), "x": list(n["x_axis"]), "r": n["radius"] * MM}
        if k == "TORUS":
            return {"type": "torus", "p": _mm(n["centre"]), "axis": list(n["axis"]), "x": list(n["x_axis"]),
                    "r": n["major_radius"] * MM, "r2": n["minor_radius"] * MM}
        if k == "SPUN_SURF":
            return {"type": "revolution", "p": _mm(n["base"]), "axis": list(n["axis"]), "curve": self._profile(n["profile"])}
        if k == "SWEPT_SURF":
            return {"type": "extrusion", "d": list(n["sweep"]), "curve": self._profile(n["section"])}
        if k == "OFFSET_SURF":
            return {"type": "offset", "base": self.surface(n["surface"]), "d": n["offset"] * MM * (-1 if _sign(n) else 1)}
        if k == "B_SURFACE":
            return self._bsurface(n)
        if k == "BLENDED_EDGE":
            return self._blend(n)
        raise CadError("unknown", f"superficie {k}")

    def _profile(self, i: int) -> dict:
        c = self.curve(i)
        if c["type"] not in ("line", "circle", "ellipse", "bspline"):
            raise CadError("damaged", "perfil de superficie")
        return c

    def _list(self, i: int, field: str) -> list:
        n = self.x.get(i)
        if n is None or field not in n:
            raise CadError("damaged", "faltan datos de una B-spline")
        return n[field]

    def _poles(self, i: int, count: int, dim: int, rational: bool, scale: float = MM):
        v = np.array(self._list(i, "vertices"), float)
        if count < 2 or dim < 2 or len(v) != count * dim:
            raise CadError("damaged", "los puntos de una B-spline no cuadran")
        v = v.reshape(count, dim)
        if not rational:
            return v * scale, None
        if (v[:, -1] <= 0).any():
            raise CadError("damaged", "pesos de una B-spline")
        return v[:, :-1] / v[:, -1:] * scale, v[:, -1]

    def _knots(self, k: int, m: int, n: int, count: int, degree: int):
        knots, mults = self._list(k, "knots")[:max(n, 0)], self._list(m, "mult")[:max(n, 0)]     # detrás puede venir relleno
        if (len(knots) != n or len(mults) != n or n < 2 or not 1 <= degree <= 25 or sum(mults) != count + degree + 1 or min(mults) < 1
                or any(b <= a for a, b in zip(knots, knots[1:]))):
            raise CadError("damaged", "los nudos de una B-spline no cuadran")
        return list(knots), list(mults)

    def _bsurface(self, n) -> dict:
        s = self.x.get(n["nurbs"])
        if s is None or s.kind != "NURBS_SURF":
            raise CadError("damaged", "B-spline sin datos")
        nu, nv, dim = s["n_u_vertices"], s["n_v_vertices"], s["vertex_dim"]
        p, w = self._poles(s["bspline_vertices"], nu * nv, dim, bool(s["rational"]))
        uk, um = self._knots(s["u_knots"], s["u_knot_mult"], s["n_u_knots"], nu, s["u_degree"])
        vk, vm = self._knots(s["v_knots"], s["v_knot_mult"], s["n_v_knots"], nv, s["v_degree"])
        return {"type": "bspline", "udegree": s["u_degree"], "vdegree": s["v_degree"], "poles": p.reshape(nu, nv, 3).tolist(),
                "weights": None if w is None else w.reshape(nu, nv).tolist(), "uknots": uk, "umults": um, "vknots": vk, "vmults": vm}

    def _rolling(self, n):
        """Las dos superficies de apoyo de un redondeo, desplazadas hasta el camino del centro de la bola."""
        out = []
        for i, r in zip(n["surface"], n["range"]):
            node = self.x.get(i)
            if node is None or r == NULL:
                raise CadError("damaged", "redondeo sin apoyo")
            out.append((self.surface(i), r * MM * (-1 if _sign(node) else 1)))
        return out

    def _blend(self, n) -> dict:
        """Redondeo de bola: un arco en cada punto del camino del centro, unidos por una B-spline racional que pasa por todos."""
        if n["blend_type"] != "R":
            raise CadError("unknown", "redondeo de borde vivo")
        (s1, r1), (s2, r2) = self._rolling(n)
        if abs(abs(r1) - abs(r2)) > 1e-9 or not r1:
            raise CadError("unknown", "redondeo de radio variable")
        spine = self.curve(n["spine"])
        if spine["type"] in ("circle", "ellipse"):      # la vuelta entera, por puntos: a menos de una millonésima de su radio
            a = np.linspace(0, 2 * np.pi, 97)
            c = G.interpolate(G.curve_points(spine, a), a)
            spine = {"type": "bspline", "degree": c["degree"], "poles": c["poles"].tolist(), "weights": None, "knots": c["knots"].tolist(), "mults": c["mults"]}
        f = G.flat_knots(spine) if spine["type"] == "bspline" else None
        if f is None:
            raise CadError("unknown", f"redondeo sobre {spine['type']}")
        o1, o2 = ({"type": "offset", "base": s, "d": r} for s, r in ((s1, r1), (s2, r2)))
        t = np.linspace(f[0], f[-1], 4 * len(spine["poles"]) + 1)

        def arcs(t):
            c = G.onto_both(o1, o2, G.spline_points(spine, t))
            if c is None:
                raise CadError("unknown", "redondeo entre superficies curvas libres")
            a, b = c - r1 * G.signed(s1, c)[1], c - r2 * G.signed(s2, c)[1]
            m = G.unit((a - c) + (b - c))
            w = np.sum((a - c) * m, 1) / abs(r1)            # coseno de medio arco
            if w.min() < 0.05:
                raise CadError("unknown", "redondeo de casi media vuelta")
            return c, np.stack([a, c + m * (abs(r1) / w)[:, None], b], 1), w

        c, p, w = arcs(t)
        # la normal natural de un redondeo va de su centro hacia fuera: por ahí se sabe de qué apoyo a cuál va el arco
        if np.sum(np.cross(c[1:] - c[:-1], p[:-1, 2] - p[:-1, 0]) * (p[:-1, 1] - c[:-1])) < 0:
            (s1, r1), (s2, r2), o1, o2 = (s2, r2), (s1, r1), o2, o1
            c, p, w = arcs(t)
        while True:                     # más arcos hasta que lo de en medio también esté a un radio del centro
            h = np.concatenate([p, np.ones((len(t), 3, 1))], 2)
            h[:, 1] *= w[:, None]
            b = G.interpolate(h.reshape(len(t), 12), t)
            q = b["poles"].reshape(-1, 3, 4)
            s = {"type": "bspline", "udegree": b["degree"], "vdegree": 2, "poles": (q[..., :3] / q[..., 3:]).tolist(),
                 "weights": q[..., 3].tolist(), "uknots": b["knots"].tolist(), "umults": b["mults"], "vknots": [0.0, 1.0], "vmults": [3, 3]}
            mid = (t[1:] + t[:-1]) / 2
            c = arcs(mid)[0]
            off = np.max([np.abs(np.linalg.norm(G.surface_points(s, np.column_stack([mid, np.full(len(mid), v)])) - c, axis=1) - abs(r1))
                          for v in (0.0, 0.25, 0.5, 0.75, 1.0)], axis=0)
            err = float(off.max())
            if err <= TOL or len(t) > MAX_FIT:
                break
            t = np.sort(np.concatenate([t, mid[off > TOL]]))
            c, p, w = arcs(t)
        self._note(n, err, "redondeo")
        s["ball"], s["spine"] = abs(r1), spine
        return s

    def _blend_points(self, n):
        """Los puntos de un redondeo por sus propios parámetros: u, el del camino del centro; v, de 0 a 1 por el arco de un apoyo al otro."""
        surface = self.surface(n.id)        # comprueba antes que es de los que se saben hacer
        (s1, r1), (s2, r2) = self._rolling(n)
        o1, o2 = ({"type": "offset", "base": s, "d": r} for s, r in ((s1, r1), (s2, r2)))
        spine, node = surface["spine"], self.x.get(n["spine"])
        if node.kind == "INTERSECTION":
            where = self._chart(node, o1, o2, spine)
        elif node.kind in ("CIRCLE", "ELLIPSE", "B_CURVE"):
            own = self.curve(n["spine"])
            where = lambda u: G.curve_points(own, u)  # noqa: E731
        else:
            raise CadError("unknown", f"curva sobre un redondeo de {node.kind}")
        back = _sign(node)

        def at(uv):
            c = G.onto_both(o1, o2, where(uv[:, 0]))
            a, b = -r1 * G.signed(s1, c)[1], -r2 * G.signed(s2, c)[1]
            v = uv[:, 1] if back else 1 - uv[:, 1]      # el sentido, medido en 28 aristas de piezas libres: caen a menos de 1e-5 mm
            w = np.arccos(np.clip(np.sum(a * b, 1) / r1 ** 2, -1, 1))
            return c + (np.sin((1 - v) * w)[:, None] * a + np.sin(v * w)[:, None] * b) / np.sin(w)[:, None]
        return at

    def _chart(self, n, s1, s2, c):
        """Los puntos de un cruce por su parámetro: entre dos puntos de la lista va con lo que se avanza por la tangente del primero,
        y cada tramo a la escala que hace que no haya saltos (manual, INTERSECTION)."""
        chart = self.x.get(n["chart"])
        p = np.array(chart["hvec"], float) * MM
        step = np.diff(p, axis=0)
        size = np.linalg.norm(step, axis=1)
        tan = G.unit(np.cross(G.signed(s1, p)[1], G.signed(s2, p)[1]))
        near = np.vstack([step, step[-1:]])
        tan *= np.where(np.sum(tan * near, 1) < 0, -1.0, 1.0)[:, None]
        ahead, behind = np.sum(tan[:-1] * step, 1) / size, np.sum(tan[1:] * step, 1) / size
        f = np.empty(len(size))
        f[0] = chart["base_scale"]
        for i in range(1, len(f)):
            f[i] = f[i - 1] * behind[i - 1] / ahead[i]
        t = chart["base_parameter"] + np.concatenate([[0.0], np.cumsum(size * f / MM)])
        own = G.nearest(c, p)               # dónde cae cada punto en nuestra B-spline
        if np.any(np.diff(own) <= 0):
            raise CadError("mismatch", "camino de un redondeo desordenado")

        def at(u):
            i = np.clip(np.searchsorted(t, u, side="right") - 1, 0, len(f) - 1)
            want = (u - t[i]) * MM * ahead[i] / f[i]
            lo, hi = own[i], own[i + 1]
            for _ in range(50):
                m = (lo + hi) / 2
                less = np.sum((G.spline_points(c, m) - p[i]) * tan[i], 1) < want
                lo, hi = np.where(less, m, lo), np.where(less, hi, m)
            return G.spline_points(c, (lo + hi) / 2)
        return at

    def _note(self, n, err: float, what: str) -> None:
        if not err <= FIT:
            raise CadError("unknown", f"{what} con un error de {err:.3g} mm")
        self.approx[n.id] = err

    # ------------------------------------------------------------------------------------------------ curvas
    def curve(self, i: int) -> dict:
        return self._once(self.c, i, self._curve)

    def _curve(self, n) -> dict:
        k = n.kind
        if k == "LINE":
            return {"type": "line", "p": _mm(n["pvec"]), "d": list(n["direction"])}
        if k == "CIRCLE":
            return {"type": "circle", "p": _mm(n["centre"]), "axis": list(n["normal"]), "x": list(n["x_axis"]), "r": n["radius"] * MM}
        if k == "ELLIPSE":
            return {"type": "ellipse", "p": _mm(n["centre"]), "axis": list(n["normal"]), "x": list(n["x_axis"]),
                    "r": n["major_radius"] * MM, "r2": n["minor_radius"] * MM}
        if k == "B_CURVE":
            return self._bcurve(n, MM)
        if k == "INTERSECTION":
            return self._cross(n)
        if k == "SP_CURVE":
            return self._on_surface(n)
        raise CadError("unknown", f"curva {k}")

    def _bcurve(self, n, scale: float) -> dict:
        s = self.x.get(n["nurbs"])
        if s is None or s.kind != "NURBS_CURVE":
            raise CadError("damaged", "B-spline sin datos")
        p, w = self._poles(s["bspline_vertices"], s["n_vertices"], s["vertex_dim"], bool(s["rational"]), scale)
        k, m = self._knots(s["knots"], s["knot_mult"], s["n_knots"], s["n_vertices"], s["degree"])
        return {"type": "bspline", "degree": s["degree"], "poles": p.tolist(), "weights": None if w is None else w.tolist(),
                "knots": k, "mults": m}

    def _real(self, i: int):
        """La superficie de un cruce para medir contra ella. La de contorno de un redondeo no trae forma: vale su apoyo."""
        n = self.x.get(i)
        if n is None:
            raise CadError("damaged", "cruce sin superficie")
        if n.kind != "BLEND_BOUND":
            return self.surface(i), None
        b = self.x.get(n["blend"])
        if b is None or b.kind != "BLENDED_EDGE" or n["boundary"] not in (0, 1):
            raise CadError("damaged", "contorno de un redondeo")
        return None, (b, n["boundary"])

    def _cross(self, n) -> dict:
        """El cruce de dos superficies: los puntos que trae el archivo y otros en medio, llevados a las dos."""
        chart = self.x.get(n["chart"])
        if chart is None or len(chart["hvec"]) < 2:
            raise CadError("damaged", "cruce sin puntos")
        pts = np.array(chart["hvec"], float) * MM
        ends = []
        for field, at in (("start", 0), ("end", -1)):
            lim = self.x.get(n[field])
            if lim is not None and lim["type"] == "T" and lim["hvec"]:
                ends.append((at, np.array(lim["hvec"][0]) * MM))     # la punta exacta queda justo fuera de la lista
        for at, p in ends:
            if np.linalg.norm(p - pts[at]) > 1e-7:
                pts = np.vstack([p, pts]) if at == 0 else np.vstack([pts, p])
        a, b = (self._real(i) for i in n["surface"])
        if a[1] or b[1]:
            return self._edge_of_blend(n, a, b, pts)

        def off(p):
            d = [G.signed(s[0], p) for s in (a, b)]
            if None in d:
                raise CadError("unknown", "cruce de superficies curvas libres")
            return np.maximum(np.abs(d[0][0]), np.abs(d[1][0]))
        return self._through(n, pts, lambda p: G.onto_both(a[0], b[0], p), off)

    def _edge_of_blend(self, n, a, b, pts) -> dict:
        """Donde un redondeo toca su apoyo: el centro de la bola, bajado al apoyo."""
        blend, side = a[1] or b[1]
        (s1, r1), (s2, r2) = self._rolling(blend)
        o1, o2 = ({"type": "offset", "base": s, "d": r} for s, r in ((s1, r1), (s2, r2)))

        def put(p, k):
            s, r = ((s1, r1), (s2, r2))[k]
            got = G.signed(s, p)
            if got is None:
                raise CadError("unknown", "redondeo entre superficies curvas libres")
            c = G.onto_both(o1, o2, p + (r - got[0])[:, None] * got[1])
            d, normal = G.signed(s, c)
            return c - d[:, None] * normal

        # la referencia dice que el apoyo es el otro índice; se comprueba con los puntos del propio archivo
        tries = [(float(np.linalg.norm(put(pts, k) - pts, axis=1).max()), k) for k in (1 - side, side)]
        err, k = min(tries)
        if err > 10 * TOL:
            raise CadError("unknown", f"contorno de un redondeo a {err:.3g} mm")
        return self._through(n, pts, lambda p: put(p, k), lambda p: np.linalg.norm(put(p, k) - p, axis=1))

    def _through(self, n, pts, exact, off) -> dict:
        """B-spline por los puntos del archivo, afinada hasta que lo de en medio también está donde toca. `off` = a cuánto están
        unos puntos de sus superficies: donde las dos casi se rozan, llevarlos (`exact`) los mueve mucho sin acercarlos."""
        far = off(pts)
        if 10 * TOL < far.max() <= NEAR:            # el archivo los guarda con menos precisión que las superficies: se bajan a ellas
            pts = exact(pts)
            far = off(pts)
        if far.max() > 10 * TOL:
            raise CadError("mismatch", f"los puntos de un cruce están a {far.max():.3g} mm de sus superficies")
        for _ in range(8):
            check()
            c = {"type": "bspline", **G.interpolate(pts)}
            t = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
            mid = G.spline_points(c, (t[1:] + t[:-1]) / 2)
            gap = off(mid)
            more = gap >= TOL
            if not more.any() or len(pts) > MAX_FIT:
                break
            pts = np.insert(pts, np.nonzero(more)[0] + 1, exact(mid)[more], axis=0)
        self._note(n, float(max(gap.max(), far.max())), "cruce")
        return {"type": "bspline", "degree": c["degree"], "poles": c["poles"].tolist(), "weights": None,
                "knots": c["knots"].tolist(), "mults": c["mults"]}

    def _on_surface(self, n) -> dict:
        """Una curva dibujada en los parámetros de una superficie: puntos exactos y B-spline por ellos."""
        flat = self.x.get(n["b_curve"])
        host = self.x.get(n["surface"])
        if flat is None or flat.kind != "B_CURVE" or host is None:
            raise CadError("damaged", "curva sobre una superficie")
        c, s = self._bcurve(flat, 1.0), self.surface(n["surface"])
        if len(c["poles"][0]) != 2:
            raise CadError("damaged", "curva sobre una superficie")
        base, d = (s["base"], s["d"]) if s["type"] == "offset" else (s, 0.0)
        scale = _uv_scale(base)
        if s["type"] == "plane":        # en un plano es la misma B-spline, exacta
            o, a, x, y = G._axes(s)
            q = np.array(c["poles"]) * scale
            return {**c, "poles": (o + q[:, :1] * x + q[:, 1:] * y).tolist()}
        f = G.flat_knots(c)
        lo, hi = f[c["degree"]], f[-c["degree"] - 1]

        on_blend = self._blend_points(host) if host.kind == "BLENDED_EDGE" else None

        def at(t):
            if on_blend:
                return on_blend(G.spline_points(c, t))
            uv = G.spline_points(c, t) * scale
            if base["type"] not in G.FREE:
                return G.surface_points(base, uv) if not d else _no("offset")
            j = G.jet(base, uv)
            return j[0, 0] + d * G.unit(np.cross(j[1, 0], j[0, 1]))
        out, gap = G.fit(at, [k for k in c["knots"] if lo <= k <= hi], TOL, MAX_FIT)
        self._note(n, gap, "curva sobre una superficie")
        return {"type": "bspline", **out}


def _uv_scale(s) -> np.ndarray:
    """De los parámetros del archivo (metros o radianes) a los de `geom` (mm o radianes)."""
    length = {"line": MM}
    k = s["type"]
    return np.array({"plane": (MM, MM), "cylinder": (1, MM), "cone": (1, MM), "sphere": (1, 1), "torus": (1, 1), "bspline": (1, 1),
                     "revolution": (length.get(s.get("curve", {}).get("type"), 1), 1),
                     "extrusion": (length.get(s.get("curve", {}).get("type"), 1), MM)}.get(k) or _no(k), float)


def _no(k):
    raise CadError("unknown", f"curva sobre {k}")


# ------------------------------------------------------------------------------------------------------------ pieza
@untrusted
def solids(x) -> list[dict]:
    """Los sólidos del archivo. Las láminas y los alambres de trabajo no cuentan."""
    return [s for n in x.nodes.values() if n.kind == "BODY" and n["body_type"] == 1 for s in seam.lumps(_solid(x, n))]


def _solid(x, body) -> dict:
    g = _Geo(x)
    faces, edges, vertices, eid, vid = [], [], [], {}, {}

    def vertex(i: int):
        n = x.get(i)
        if n is None:
            return None
        if i not in vid:
            p = x.get(n["point"])
            if p is None:
                raise CadError("damaged", "vértice sin punto")
            vid[i] = len(vertices)
            vertices.append({"p": _mm(p["pvec"]), "tol": _tol(n["tolerance"])})
        return vid[i]

    def edge(i: int) -> int:
        if i in eid:
            return eid[i]
        n = x.get(i)
        fins, f = [], x.get(n["fin"]) if n is not None else None
        while f is not None and f.id not in {q.id for q in fins}:
            fins.append(f)
            f = x.get(f["other"])
        if len([q for q in fins if x.get(q["loop"])]) != 2 or len(fins) != 2 or _sign(fins[0]) == _sign(fins[1]):
            raise CadError("mismatch", "una arista no separa dos caras")
        ahead, back = sorted(fins, key=_sign)
        c, flip = _edge_curve(x, g, n, ahead)
        eid[i] = len(edges)
        edges.append({"curve": c, "flip": flip, "a": vertex(back["vertex"]), "b": vertex(ahead["vertex"]), "tol": _tol(n["tolerance"])})
        return eid[i]

    for lump, region in enumerate(x.chain(body["region"])):
        if region["type"] != "S":
            continue
        for shell in x.chain(region["shell"]):
            for f in x.chain(shell["face"]):
                if len(faces) >= MAX_FACES:
                    raise CadError("too_big", "demasiadas caras")
                s = x.get(f["surface"])
                if s is None:
                    raise CadError("unknown", "una cara sin superficie")
                loops = []
                for lp in x.chain(f["loop"]):
                    first = x.get(lp["fin"])
                    if first is None:
                        raise CadError("damaged", "contorno vacío")
                    if x.get(first["edge"]) is None:
                        loops.append({"vertex": vertex(first["vertex"])})
                        continue
                    loops.append([[edge(q["edge"]), not _sign(q)] for q in _ring(x, first)])
                surface = g.surface(f["surface"])
                faces.append({"surface": surface, "flip": _sign(f) != _sign(s), "loops": loops, "kind": s.kind, "lump": lump})
    if not faces:
        raise CadError("no_solid")
    return {"faces": faces, "edges": edges, "vertices": vertices, "approx": max(g.approx.values(), default=0.0),
            "approx_count": len(g.approx)}


def _ring(x, first):
    out, q = [], first
    while True:
        out.append(q)
        q = x.get(q["forward"])
        if q is None or len(out) > 1_000_000:
            raise CadError("damaged", "contorno abierto")
        if q.id == first.id:
            return out


def _tol(t: float) -> float:
    return 0.0 if t == NULL else abs(t) * MM


def _edge_curve(x, g, n, fin) -> tuple[dict, bool]:
    """(curva, si la arista va al revés que ella)."""
    c = x.get(n["curve"]) or x.get(fin["curve"])
    if c is None:
        raise CadError("damaged", "arista sin curva")
    flip = _sign(c)
    if c.kind == "TRIMMED_CURVE":
        base = x.get(c["basis_curve"])
        if base is None:
            raise CadError("damaged", "arista sin curva")
        c, flip = base, flip != _sign(base)
    return g.curve(c.id), flip
