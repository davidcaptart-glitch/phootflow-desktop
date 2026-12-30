"""Las piezas de Inventor (`.ipt`): la forma en ASM, de la familia ACIS, a la pieza neutra de `brep`.

El `.ipt` es un archivo compuesto de Microsoft (`cfb`). La forma va en un flujo comprimido, detrás de `ASM BinaryFile4`: una lista de
registros en la que cada dato dice de qué tipo es y los registros se citan por su número. Aprendido de los modelos de ensayo del NIST
(dominio público), mirando solo sus archivos y comparando con su STEP. Lo que va detrás de la forma (el historial) no se lee.

Las curvas y superficies que son el cruce de dos o un redondeo traen dentro una B-spline con su margen: se usa esa, y el margen queda en
`tol` y en `approx`.
"""
from __future__ import annotations

import math
import struct
import zlib

import numpy as np

from . import cfb, seam
from . import geom as G
from .errors import CadError, check, untrusted
from .sldprt import MAX_FILE, Budget

MARK = b"ASM BinaryFile4"
PACKED = bytes.fromhex("9ec22ba4")
MAX_RECORDS = 2_000_000
MAX_POLES = 1_000_000
FAR = 1e8                               # mm
STRING = {7: ("<B", 1), 8: ("<H", 2), 9: ("<I", 4), 18: ("<I", 4)}


class Name(str):
    """Una palabra del formato (no un texto del usuario)."""


class Ref(int):
    """El número de otro registro; -1 = ninguno."""


def blocks(b: bytes) -> list[bytes]:
    """Los bloques ASM del archivo, en su orden."""
    if len(b) > MAX_FILE:
        raise CadError("too_big")
    if not b.startswith(cfb.MAGIC):
        raise CadError("not_inventor")
    budget, out = Budget(), []
    for _, d in cfb.streams(b):
        if not d.startswith(PACKED):
            continue
        data = budget.inflate(d[18:], zlib.MAX_WBITS)
        i = data.find(MARK) if data else -1
        if i >= 0:
            out.append(data[i:])
    if not out:
        raise CadError("no_shape")
    return out


def records(b: bytes) -> tuple[list, list[list]]:
    """(datos de la cabecera, registros). Un registro: su nombre («plane-surface») y sus datos (Ref, Name, bool, int, float, texto,
    vector)."""
    out, start, rec, head, i = [], [], [], [], 31
    rec = start                                                     # delante del primer nombre: programa, fecha, unidad y precisión
    try:
        while True:
            t = b[i]
            i += 1
            if t in (13, 14):
                n = b[i]
                word = b[i + 1:i + 1 + n].decode("latin-1")
                i += 1 + n
                if head is not None:
                    head.append(word)
                    if t == 13:
                        rec, head = ["-".join(head)], None
                else:
                    rec.append(Name(word))
            elif t == 17:
                if head is not None:
                    raise CadError("damaged", "registro sin nombre")
                if rec[0].startswith(("Begin-of-", "End-of-")):
                    return start, out
                out.append(rec)
                head = []
                if len(out) > MAX_RECORDS:
                    raise CadError("too_big")
                if len(out) % 5000 == 0:
                    check()
            elif head or head is not None and out:
                raise CadError("damaged", "registro sin nombre")
            elif t == 6:
                rec.append(struct.unpack_from("<d", b, i)[0])
                i += 8
            elif t in (4, 12, 21):
                v = struct.unpack_from("<i", b, i)[0]
                rec.append(Ref(v) if t == 12 else v)
                i += 4
            elif t in (10, 11):
                rec.append(t == 10)
            elif t in (19, 20):
                rec.append(struct.unpack_from("<3d", b, i))
                i += 24
            elif t in (15, 16):
                rec.append(Name("{" if t == 15 else "}"))
            elif t in STRING:
                form, k = STRING[t]
                n = struct.unpack_from(form, b, i)[0]
                rec.append(b[i + k:i + k + n].decode("latin-1"))
                i += k + n
            else:
                raise CadError("unknown", f"dato de tipo {t}")
    except (IndexError, struct.error):
        raise CadError("damaged", "la forma está cortada") from None


def _is(t, word: str) -> bool:
    return isinstance(t, Name) and t == word


class _Model:
    def __init__(self, start: list, recs: list[list]):
        self.recs = recs
        self.mm = next(v for v in start if isinstance(v, float))    # lo que mide su unidad, en mm
        if not 1e-6 < self.mm < 1e6:
            raise CadError("damaged", "unidades")
        self.subs: list[list] = []                                  # las piezas entre llaves, por orden: «ref n» cita una
        for r in recs:
            if "{" in r:
                self._collect(r)
        self.cache: dict[tuple, tuple] = {}
        self.approx: dict[int, float] = {}

    def _collect(self, r):
        open_ = []
        for i, t in enumerate(r):
            if _is(t, "{"):
                if not _is(r[i + 1] if i + 1 < len(r) else None, "ref"):
                    self.subs.append([])
                    open_.append((i, len(self.subs) - 1))
                else:
                    open_.append((i, None))
            elif _is(t, "}"):
                if not open_:
                    raise CadError("damaged", "llaves")
                at, k = open_.pop()
                if k is not None:
                    self.subs[k] = r[at + 1:i]

    def get(self, i, kind: str = "") -> list:
        if not isinstance(i, Ref) or not 0 <= i < len(self.recs):
            raise CadError("damaged", "falta un registro")
        r = self.recs[i]
        if kind and r[0].split("-")[-1] != kind:
            raise CadError("damaged", f"se esperaba {kind}")
        return r

    def chain(self, i, kind: str, step: int):
        """Los registros enlazados desde `i` hasta el final."""
        seen = set()
        while i != -1:
            if i in seen:
                raise CadError("damaged", "lista que da vueltas")
            seen.add(i)
            r = self.get(i, kind)
            yield i, r
            i = r[step]

    def at(self, p) -> list:
        out = [x * self.mm for x in p]
        if not all(abs(x) < FAR for x in out):
            raise CadError("damaged", "un punto fuera de sitio")
        return out

    def sub(self, r, k: int) -> list:
        """Lo que hay entre las llaves que empiezan en `k`, siguiendo la cita si la hay."""
        if not _is(r[k], "{"):
            raise CadError("unknown", "curva o superficie sin datos")
        if _is(r[k + 1], "ref"):
            if not isinstance(r[k + 2], int) or not 0 <= r[k + 2] < len(self.subs):
                raise CadError("damaged", "cita perdida")
            return self.subs[r[k + 2]]
        deep = 0
        for j in range(k, len(r)):
            deep += _is(r[j], "{") - _is(r[j], "}")
            if not deep:
                return r[k + 1:j]
        raise CadError("damaged", "llaves")

    # --------------------------------------------------------------------------------------------- superficies
    def surface(self, i) -> tuple[dict, bool]:
        """(superficie, si la cara normal de ASM va contra la suya)."""
        key = ("s", int(i))
        if key not in self.cache:
            self.cache[key] = self._surface(i, self.get(i, "surface"))
        return self.cache[key]

    def _surface(self, i, r) -> tuple[dict, bool]:
        k, d = r[0], r[4:]
        if k == "plane-surface":
            return {"type": "plane", "p": self.at(d[0]), "axis": list(d[1]), "x": _across(d[1], d[2])}, False
        if k == "cone-surface":
            base, axis, major, ratio = d[:4]
            sin, cos = [v for v in d[4:] if isinstance(v, float)][:2]
            into = cos < 0
            if abs(ratio - 1) > 1e-9:
                if abs(sin) > 1e-12 or not 0 < ratio < 1:
                    raise CadError("unknown", "cono elíptico")
                a = math.hypot(*major) * self.mm
                return {"type": "extrusion", "d": _unit(axis), "curve": {"type": "ellipse", "p": self.at(base), "axis": _unit(axis),
                                                                         "x": _across(axis, major), "r": a, "r2": a * ratio}}, into
            s = {"type": "cylinder", "p": self.at(base), "axis": list(axis), "x": _across(axis, major), "r": math.hypot(*major) * self.mm}
            if abs(sin) > 1e-12:
                s.update(type="cone", sin=-sin if into else sin, cos=abs(cos))
            return s, into
        if k == "sphere-surface":
            return {"type": "sphere", "p": self.at(d[0]), "axis": list(d[3]), "x": _across(d[3], d[2]), "r": abs(d[1]) * self.mm}, d[1] < 0
        if k == "torus-surface":
            return {"type": "torus", "p": self.at(d[0]), "axis": list(d[1]), "x": _across(d[1], d[4]), "r": d[2] * self.mm,
                    "r2": abs(d[3]) * self.mm}, d[3] < 0
        if k == "spline-surface":
            q = self.sub(r, 5)
            s, tol = self._net(q)
            self.approx[int(i)] = tol
            return s, bool(d[0])
        raise CadError("unknown", f"superficie {k}")

    def curve(self, i) -> tuple[dict, bool, float]:
        """(curva, si ASM la recorre al revés, su margen)."""
        key = ("c", int(i))
        if key not in self.cache:
            self.cache[key] = self._curve(i, self.get(i, "curve"))
        return self.cache[key]

    def _curve(self, i, r):
        k, d = r[0], r[4:]
        if k == "straight-curve":
            return {"type": "line", "p": self.at(d[0]), "d": _unit(d[1])}, False, 0.0
        if k == "ellipse-curve":
            a = math.hypot(*d[2]) * self.mm
            c = {"type": "circle", "p": self.at(d[0]), "axis": _unit(d[1]), "x": _across(d[1], d[2]), "r": a}
            if abs(d[3] - 1) > 1e-12:
                c.update(type="ellipse", r2=a * d[3])
            return c, False, 0.0
        if k == "intcurve-curve":
            q = self.sub(r, 5)
            c, tol = self._spline(q)
            self.approx[int(i)] = tol
            return c, bool(d[0]), tol
        raise CadError("unknown", f"curva {k}")

    def _knots(self, q, j: int, n: int, deg: int):
        """`n` parejas (nudo, veces); los de los extremos van una vez menos de lo que toca."""
        ks, ms = list(q[j:j + 2 * n:2]), list(q[j + 1:j + 2 * n:2])
        if len(ms) != n or n < 2 or not all(isinstance(m, int) and m > 0 for m in ms) or not all(isinstance(x, float) for x in ks):
            raise CadError("damaged", "nudos de una B-spline")
        if ms[0] != deg or ms[-1] != deg:
            raise CadError("unknown", "B-spline sin extremos fijos")
        ms[0] += 1
        ms[-1] += 1
        return ks, ms, sum(ms) - deg - 1, j + 2 * n

    @staticmethod
    def _numbers(q, j: int, n: int) -> list:
        v = q[j:j + n]
        if n > 4 * MAX_POLES or len(v) != n or not all(isinstance(x, float) for x in v):
            raise CadError("damaged", "puntos de una B-spline")
        return v

    @staticmethod
    def _top(q, skip: int = 0):
        """Dónde están las B-spline de este nivel (no las de dentro de otras llaves)."""
        deep = 0
        for j, t in enumerate(q):
            if isinstance(t, Name):
                deep += (t == "{") - (t == "}")
                if not deep and t in ("nubs", "nurbs"):
                    yield j

    def _spline(self, q) -> tuple[dict, float]:
        j = next(self._top(q), None)
        if j is None:
            raise CadError("unknown", f"curva {q[0] if q else ''}")
        dim, deg, n = 4 if q[j] == "nurbs" else 3, q[j + 1], q[j + 3]
        ks, ms, count, k = self._knots(q, j + 4, n, deg)
        v = self._numbers(q, k, count * dim)
        p = [self.at(v[a:a + 3]) for a in range(0, len(v), dim)]
        tol = q[k + count * dim]
        return {"type": "bspline", "degree": deg, "poles": p, "weights": v[3::4] if dim == 4 else None, "knots": ks, "mults": ms}, \
            tol * self.mm if isinstance(tol, float) else 0.0

    def _net(self, q) -> tuple[dict, float]:
        for j in self._top(q):
            if len(q) < j + 10 or not all(type(x) is int for x in q[j + 1:j + 9]):
                continue
            dim, du, dv, nu, nv = 4 if q[j] == "nurbs" else 3, q[j + 1], q[j + 2], q[j + 7], q[j + 8]
            uk, um, cu, k = self._knots(q, j + 9, nu, du)
            vk, vm, cv, k = self._knots(q, k, nv, dv)
            v = self._numbers(q, k, cu * cv * dim)
            tol = q[k + cu * cv * dim]
            rows = [[(b * cu + a) * dim for b in range(cv)] for a in range(cu)]
            return {"type": "bspline", "udegree": du, "vdegree": dv, "poles": [[self.at(v[x:x + 3]) for x in row] for row in rows],
                    "weights": [[v[x + 3] for x in row] for row in rows] if dim == 4 else None, "uknots": uk, "umults": um,
                    "vknots": vk, "vmults": vm}, tol * self.mm if isinstance(tol, float) else 0.0
        raise CadError("unknown", f"superficie {q[0] if q else ''}")

    # --------------------------------------------------------------------------------------------- la pieza
    def _round(self, i, c):
        """Los usos de una arista, dando la vuelta a su alrededor."""
        j, left = i, 1000
        while True:
            yield j
            j, left = c[6], left - 1
            if j in (i, -1):
                return
            if not left:
                raise CadError("damaged", "arista que da vueltas")
            c = self.get(j, "coedge")

    def solid(self, body) -> dict | None:
        faces, edges, vertices, eid, vid, uses = [], [], [], {}, {}, {}
        if body[6] != -1:
            raise CadError("unknown", "cuerpo movido")

        def vertex(i, tol=0.0) -> int:
            if int(i) not in vid:
                p = self.get(self.get(i, "vertex")[6], "point")
                vid[int(i)] = len(vertices)
                vertices.append({"p": self.at(p[4]), "tol": tol})
            return vid[int(i)]

        def side(i, c) -> int:
            """Donde la pieza se toca a sí misma en una línea hay cuatro caras: son dos aristas en el mismo sitio. Dando la vuelta a la
            arista, el material queda entre una cara que la recorre al revés y la siguiente. Si una de ellas pasa de largo (un agujero que
            roza el fondo de un hueco), es consigo misma con quien se junta."""
            ring = [(int(j), bool(q[8]), q[9]) for j in self._round(i, c) for q in [self.get(j, "coedge")]]
            if len(ring) < 3:
                return 0
            if len(ring) % 2 or any(a[1] == b[1] for a, b in zip(ring, ring[1:])):
                raise CadError("mismatch", "una arista no separa dos caras")
            k = next(k for k, q in enumerate(ring) if q[0] == int(i))
            if any(q[2] == ring[j - 1][2] for j, q in enumerate(ring) if q[1]):
                return ring[k if ring[k][1] else (k + 1) % len(ring)][0]
            return ring[k if ring[k][1] else k - 1][0]

        def edge(i, part: int) -> int:
            key = int(i), part
            if key not in eid:
                e = self.get(i, "edge")
                c, back, tol = self.curve(e[9])
                if e[0] == "tedge-edge":
                    tol = max([tol] + [x * self.mm for x in e[12:13] if isinstance(x, float)])
                eid[key] = len(edges)
                edges.append({"curve": c, "flip": bool(e[10]) != back, "a": vertex(e[4]), "b": vertex(e[6]), "tol": tol})
            return eid[key]
        for n, (_, lump) in enumerate(self.chain(body[4], "lump", 4)):
            for _, shell in self.chain(lump[5], "shell", 4):
                if shell[5] != -1:
                    raise CadError("unknown", "caras en subgrupos")
                for _, f in self.chain(shell[6], "face", 4):
                    if f[10]:                                       # una lámina
                        return None
                    s, into = self.surface(f[8])
                    loops = []
                    for _, lp in self.chain(f[5], "loop", 4):
                        ring, tip = [], None
                        first = i = lp[5]
                        while True:
                            c = self.get(i, "coedge")
                            e = self.get(c[7], "edge")
                            if e[9] == -1:                          # una punta: no tiene curva
                                tip = vertex(e[4])
                            else:
                                k = edge(c[7], side(i, c))
                                ring.append([k, not c[8]])
                                uses.setdefault(k, []).append(not c[8])
                            i = c[4]
                            if i == first:
                                break
                            if len(ring) > 1_000_000 or i == -1:
                                raise CadError("damaged", "contorno abierto")
                        loops.append(ring if ring else {"vertex": tip})
                    faces.append({"surface": s, "flip": bool(f[9]) != into, "loops": loops, "kind": self.get(f[8])[0], "lump": n})
        if not faces or uses and all(len(u) == 1 for u in uses.values()):       # nada, o una lámina suelta de trabajo
            return None
        if len(uses) != len(edges) or any(sorted(u) != [False, True] for u in uses.values()):
            raise CadError("mismatch", "una arista no separa dos caras")
        shared: dict[int, int] = {}
        for e in edges:
            for v in {e["a"], e["b"]}:
                shared[v] = shared.get(v, 0) + 1
        for e in edges:                                             # un aro libre: su vértice no es una esquina
            if e["a"] == e["b"] and shared[e["a"]] == 1:
                e["a"] = e["b"] = None
        used = sorted({v for e in edges for v in (e["a"], e["b"]) if v is not None} |
                      {q["vertex"] for f in faces for q in f["loops"] if isinstance(q, dict)})
        new = {v: k for k, v in enumerate(used)}
        for e in edges:
            if e["a"] is not None:
                e["a"], e["b"] = new[e["a"]], new[e["b"]]
        for f in faces:
            f["loops"] = [{"vertex": new[q["vertex"]]} if isinstance(q, dict) else q for q in f["loops"]]
        part = {"faces": faces, "edges": edges, "vertices": [vertices[v] for v in used],
                "approx": max(self.approx.values(), default=0.0), "approx_count": len(self.approx)}
        return {**part, "gap": _gap(part)}


def _gap(part) -> float:
    """Lo más que una arista se aparta de sus superficies, en mm, donde hay una B-spline por medio. El margen que declara el archivo es
    un tope, casi siempre muy por encima."""
    worst = 0.0
    for f in part["faces"]:
        check()
        for i, _ in (q for lp in f["loops"] if not isinstance(lp, dict) for q in lp):
            c = part["edges"][i]["curve"]
            if "bspline" not in (c["type"], f["surface"]["type"]) or c["type"] == "line" and part["edges"][i]["a"] is None:
                continue
            free = c["type"] == "bspline" and part["edges"][i]["a"] is None
            t = np.linspace(*((c["knots"][0], c["knots"][-1]) if free else seam.span(part, i)), 41)
            got = G.signed(f["surface"], G.curve_points(c, t))
            worst = max(worst, float(np.abs(got[0]).max())) if got else worst
    return worst


def _unit(v) -> list:
    n = math.hypot(*v)
    if not n or not math.isfinite(n):
        raise CadError("damaged", "dirección")
    return [x / n for x in v]


def _across(axis, x) -> list:
    """`x` en perpendicular al eje, de largo 1."""
    k = sum(a * b for a, b in zip(axis, x)) / sum(a * a for a in axis)
    return _unit([b - k * a for a, b in zip(axis, x)])


@untrusted
def solids(b: bytes) -> list[dict]:
    """Los sólidos de un `.ipt`, en neutro. La forma de trabajo es la del primer bloque que trae sólidos."""
    for block in blocks(b):
        m = _Model(*records(block))
        got = [s for r in m.recs if r[0] == "body" if (s := m.solid(r))]
        if got:
            return [z for s in got for z in seam.lumps(s)]
    raise CadError("no_solid")
