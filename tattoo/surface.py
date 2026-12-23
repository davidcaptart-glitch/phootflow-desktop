"""Extender un dibujo plano, en milímetros, sobre una malla cualquiera: un cuerpo, un escaneo o un objeto (numpy, sin Qt).

    s = from_scene(sc)                             # una escena de `render3d.scene`; `no_data` = triángulos sin datos
    a = s.anchor(tri, bary)                        # o `s.hit(origen, dirección)`: el punto y hacia dónde es «arriba»
    p = s.lay(a, 60, 90, rot=15)                   # 60 × 90 mm: qué trozo del dibujo cae en cada triángulo
    p.stretch(s2)                                  # lo que se deforma, en esta postura o en otra de la misma malla

- **Cómo se extiende**: desde el ancla se camina por la malla llevando el plano tangente (mapa exponencial) y luego se relaja
  para que cada trozo conserve su forma y su tamaño lo más posible (ARAP), que es lo que hace un papel puesto sobre la piel.
  En lo que se puede desenrollar (plano, cilindro, cono) sale exacto; en una bola, se reparte lo que no cabe.
- **Costuras**: los puntos repetidos en el mismo sitio (costuras de la textura, uniones entre partes) cuentan como uno. Un
  brazalete da la vuelta entera: donde se encuentran los dos extremos, cada triángulo lleva los dos (`Patch.faces` lo repite).
- **Ancla**: triángulo, sitio dentro de él y la dirección «arriba» escrita con sus propios lados. No guarda posiciones, así que
  vale en cualquier postura o complexión de la misma malla (`topo`); en otra malla se rechaza.
- **Sin datos**: los triángulos marcados no se pisan ni se cruzan. Un agujero y el borde de la malla son lo mismo.

El dibujo va en mm con el origen en su centro, `x` a la derecha e `y` hacia arriba, mirando la superficie desde fuera. `rot`, en
grados y en el sentido de las agujas del reloj. Los triángulos tienen que mirar hacia fuera, como en glTF.
"""
from __future__ import annotations

import hashlib
import math

import numpy as np

from sculpt import atlas as A
from sculpt import mesh as M

WELD = 1e-3                                  # mm: puntos más juntos que esto son el mismo
MAX_SIDE = 2000.0                            # mm, como `model.MAX_SIZE_MM`
STEPS = 700                                  # tope de pasos al extender un dibujo
MORE = 8000                                  # tope de triángulos que se repiten al dar la vuelta


class SurfaceError(ValueError):
    """No se puede colocar ahí; el texto lo dice para el usuario."""


class OtherMesh(SurfaceError):
    """El ancla es de otra malla."""


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-30)


def _turn(x: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Lleva `x` (tangente en a) a la tangente en b con el giro más corto. a, b: normales (n, 3); x (n, 2, 3)."""
    s = a + b
    k = np.einsum("nij,nj->ni", x, b) / np.maximum(1 + np.sum(a * b, axis=1), 1e-6)[:, None]
    return x - k[..., None] * s[:, None]


class Surface:
    def __init__(self, pos, tri, no_data=None, parts=None, sign=None):
        self.pos = np.asarray(pos, float).reshape(-1, 3)
        self.tri = np.asarray(tri, np.int64).reshape(-1, 3)
        if not len(self.tri):
            raise SurfaceError("El modelo no tiene superficie donde colocar nada.")
        self.parts = parts or [{"node": None, "prim": 0, "v0": 0, "t0": 0, "nv": len(self.pos), "nt": len(self.tri)}]
        self.sign = np.ones(len(self.tri)) if sign is None else np.asarray(sign, float)      # −1: objeto reflejado
        self.no_data = np.zeros(len(self.tri), bool) if no_data is None else np.array(no_data, bool).reshape(-1)
        if len(self.no_data) != len(self.tri):
            raise ValueError("Hace falta un sí o no por triángulo")
        self.topo = self.name_of(self.tri)
        _u, first, inv = np.unique(np.round(self.pos / WELD).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        self._first, self._of = first, inv.reshape(-1)
        self.wt = self._of[self.tri]                                                        # triángulos con los puntos ya unidos
        t = self.wt
        self.solid = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2]) & ~self.no_data
        self._rings = None
        self._shape()

    @staticmethod
    def name_of(tri) -> str:
        """Lo que distingue una malla de otra: sus triángulos."""
        return hashlib.sha256(np.asarray(tri, np.int64).tobytes()).hexdigest()[:16]

    def _shape(self) -> None:
        self.p = self.pos[self._first]
        n = M.face_normals(self.p, self.wt) * self.sign[:, None]
        area = np.linalg.norm(n, axis=1)
        self.solid = self.solid & (area > 1e-12)
        self.fn = _unit(n)
        q = np.where(self.solid[:, None], n, 0.0)
        self.n = _unit(np.stack([sum(np.bincount(self.wt[:, k], q[:, j], len(self.p)) for k in range(3)) for j in range(3)], axis=1))

    def posed(self, pos) -> "Surface":
        """La misma malla en otra postura o con otra complexión: los mismos triángulos, los puntos en otro sitio."""
        pos = np.asarray(pos, float).reshape(-1, 3)
        if len(pos) != len(self.pos):
            raise OtherMesh("La malla nueva no tiene los mismos puntos.")
        s = object.__new__(Surface)
        s.__dict__.update(self.__dict__)
        s.pos = pos
        s._shape()                                                                          # las uniones, las de la malla de partida
        s._rings = None
        return s

    # ------------------------------------------------------------------ ancla
    def anchor(self, tri: int, bary=(1 / 3, 1 / 3, 1 / 3), up=(0.0, 1.0, 0.0)) -> dict:
        """Un punto de la superficie. `up`: hacia dónde queda el dibujo derecho (en el mundo), tumbado sobre la piel."""
        tri = int(tri)
        if not 0 <= tri < len(self.tri):
            raise SurfaceError("Ese punto no es de este modelo.")
        if self.no_data[tri]:
            raise SurfaceError("Ahí el escaneo no tiene datos: no se puede colocar un tatuaje.")
        if not self.solid[tri]:
            raise SurfaceError("Ese trozo de la malla no tiene superficie.")
        b = np.clip(np.asarray(bary, float), 0, None)
        b = b / max(b.sum(), 1e-30)
        a, e1, e2 = self._sides(tri)
        n = self.fn[tri]
        best = None
        for v in (np.asarray(up, float), np.array([0.0, 0, 1]), np.array([1.0, 0, 0])):
            v = v / max(np.linalg.norm(v), 1e-30)
            flat = v - n * (v @ n)
            if np.linalg.norm(flat) > 0.05:
                best = flat / np.linalg.norm(flat)
                break
        k = np.linalg.lstsq(np.column_stack([e1, e2]), best, rcond=None)[0]
        k = k / max(abs(k).max(), 1e-30)
        return {"topo": self.topo, "tri": tri, "bary": [round(float(x), 9) for x in b], "up": [round(float(x), 9) for x in k]}

    def hit(self, origin, direction, up=(0.0, 1.0, 0.0)) -> dict | None:
        """El ancla donde un rayo toca la superficie, o None si no la toca."""
        from render3d.pick import ray_hit
        d = np.asarray(direction, float)
        h = ray_hit(self.pos, self.tri, np.asarray(origin, float), d / max(np.linalg.norm(d), 1e-30))
        return None if h is None else self.anchor(h[0], (1 - h[1] - h[2], h[1], h[2]), up)

    def _sides(self, tri: int):
        a, b, c = self.p[self.wt[tri]]
        return a, b - a, c - a

    def check(self, a: dict) -> None:
        if a.get("topo") != self.topo:
            raise OtherMesh("El tatuaje se colocó en otro modelo: hay que volver a elegir el sitio.")
        if not 0 <= int(a["tri"]) < len(self.tri):
            raise SurfaceError("Ese punto no es de este modelo.")
        if self.no_data[a["tri"]]:
            raise SurfaceError("Ahí el escaneo no tiene datos: no se puede colocar un tatuaje.")

    def frame(self, a: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(punto, derecha, arriba, hacia fuera) del ancla en esta postura."""
        self.check(a)
        o, e1, e2 = self._sides(a["tri"])
        n, b = self.fn[a["tri"]], a["bary"]
        u = _unit(e1 * a["up"][0] + e2 * a["up"][1])
        return o + e1 * b[1] + e2 * b[2], np.cross(u, n), u, n

    # ------------------------------------------------------------------ extender
    def _walk(self, a: dict, right, up, o, reach: float):
        """Mapa exponencial: (x, y) de cada punto a menos de `reach` por la superficie; lo demás, NaN."""
        if self._rings is None:
            self._rings = M.Rings(self.wt[self.solid], len(self.p))
        p, n = self.p, self.n
        far = np.full(len(p), np.inf)
        xy, fr = np.full((len(p), 2), np.nan), np.zeros((len(p), 2, 3))
        v = self.wt[a["tri"]]
        axes = np.stack([right, up])
        xy[v] = (p[v] - o) @ axes.T
        far[v] = np.linalg.norm(xy[v], axis=1)
        fr[v] = _turn(np.repeat(axes[None], 3, axis=0), np.repeat(self.fn[a["tri"]][None], 3, axis=0), n[v])
        front = np.unique(v)
        while len(front):
            nb, cnt, _at = self._rings.verts(front)
            src = np.repeat(front, cnt)
            d = p[nb] - p[src]
            ln = np.linalg.norm(d, axis=1)
            c = far[src] + ln
            ok = (c < far[nb] - 1e-9 * (1 + c)) & (c <= reach)
            nb, src, d, ln, c = nb[ok], src[ok], d[ok], ln[ok], c[ok]
            if not len(nb):
                break
            k = np.lexsort((c, nb))
            k = k[np.diff(nb[k], prepend=-1) != 0]
            nb, src, d, ln, c = nb[k], src[k], d[k], ln[k], c[k]
            fnew = _turn(fr[src], n[src], n[nb])
            s = np.einsum("nij,nj->ni", fr[src] + fnew, d)                                   # con el plano a medio camino
            xy[nb] = xy[src] + s * (ln / np.maximum(np.linalg.norm(s, axis=1), 1e-30))[:, None]
            far[nb], fr[nb] = c, fnew
            front = nb
        return xy

    def flat(self, f: np.ndarray) -> np.ndarray:
        """Cada triángulo tumbado sin deformar, con su cara de fuera hacia quien mira: (n, 3, 2) en mm."""
        q = self.p[self.wt[f]]
        e1, e2 = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        x = _unit(e1)
        y = np.cross(self.fn[f], x)
        out = np.zeros((len(f), 3, 2))
        out[:, 1, 0] = np.sum(e1 * x, axis=1)
        out[:, 2] = np.column_stack([np.sum(e2 * x, axis=1), np.sum(e2 * y, axis=1)])
        return out

    def lay(self, a: dict, w: float, h: float, rot: float = 0.0, quick: bool = False) -> "Patch":
        """Extiende un dibujo de w × h mm desde el ancla. `quick`: aproximado, para mientras se arrastra."""
        if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
            raise SurfaceError("El tamaño del tatuaje tiene que estar entre 0 y 2000 mm.")
        o, right, up, _n = self.frame(a)
        r = math.radians(rot)
        right, up = right * math.cos(r) - up * math.sin(r), up * math.cos(r) + right * math.sin(r)
        near = self.p[self.wt[a["tri"]]]
        side = max(np.linalg.norm(near[i] - near[i - 1]) for i in range(3))
        half = np.array([w, h]) / 2
        reach = math.hypot(*half)
        margin = max(2.0, 0.08 * reach, 1.5 * side)
        xy = self._walk(a, right, up, o, (reach + 2 * margin) * 1.25)

        cand = np.nonzero(self.solid & np.isfinite(xy[self.wt, 0]).all(axis=1))[0]
        t = self.wt[cand]
        c, q = xy[t], self.p[t]
        d2 = np.linalg.norm(c - np.roll(c, -1, axis=1), axis=2)
        d3 = np.linalg.norm(q - np.roll(q, -1, axis=1), axis=2)
        whole = (d2 <= 1.8 * d3 + 1e-6).all(axis=1)                                          # los que no cruzan el encuentro de los dos lados
        touch = ((c.min(axis=1) <= half + margin) & (c.max(axis=1) >= -half - margin)).all(axis=1)
        keep, torn = cand[whole & touch], cand[~whole & touch]
        if a["tri"] not in keep:
            raise SurfaceError("La malla está rota en ese punto: elige otro sitio.")
        pr = A.pairs(self.wt[keep]) if len(keep) > 1 else np.zeros((0, 2), np.int64)
        lab = M.components(np.column_stack([pr, pr[:, 1]]), len(keep))[1] if len(pr) else np.arange(len(keep))
        keep = keep[lab == lab[np.nonzero(keep == a["tri"])[0][0]]]

        more = self._mend(keep, torn)
        for add in ([more, more[:0]] if len(more) else [more]):
            all_ = np.concatenate([keep, add])
            ids, vt = np.unique(self.wt[all_], return_inverse=True)
            vt = vt.reshape(-1, 3)
            u = _relax(xy[ids], vt, self.flat(all_), (8 if len(add) else 2) if quick else 40)
            c = u[vt]
            e1, e2 = c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
            if not len(add) or (e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0] > 0).all():        # si al cerrarla se dobla, se queda abierta
                break
        keep = all_
        i = int(np.nonzero(keep == a["tri"])[0][0])                                          # el ancla, otra vez en su sitio y derecha
        turn = _best_turn(self.flat(keep[i:i + 1]), u[vt[i:i + 1]])[0]
        want = _best_turn(self.flat(keep[i:i + 1]), ((near - o) @ np.stack([right, up]).T)[None])[0]
        g = want @ turn.T
        u = (u - np.asarray(a["bary"]) @ u[vt[i]]) @ g.T

        half = half + 0.5
        f, c = self._around(keep, vt, u, half)
        faces, corners = np.concatenate([keep, f]), np.concatenate([u[vt], c])
        on = ((corners.min(axis=1) <= half) & (corners.max(axis=1) >= -half)).all(axis=1)
        return Patch(self, faces[on], corners[on], (float(w), float(h)))

    def _mend(self, keep, torn):
        """Los triángulos de una grieta que se puede cerrar. En una cúpula el mapa se abre por dentro sin que el dibujo dé la vuelta a nada:
        al cerrarla, lo que hay sigue siendo un trozo sin agujeros. Si al cerrar queda un anillo o una bola, el dibujo sí da la vuelta y
        ahí se tiene que cortar."""
        if not len(torn):
            return torn
        pr = A.pairs(self.wt[torn]) if len(torn) > 1 else np.zeros((0, 2), np.int64)
        lab = M.components(np.column_stack([pr, pr[:, 1]]), len(torn))[1] if len(pr) else np.arange(len(torn))

        def shape(f):
            return len(np.unique(self.wt[f])) - len(M.edges(self.wt[f])) + len(f)
        now, on, order = shape(keep), np.zeros(len(torn), bool), np.argsort(-np.bincount(lab))
        for g in order:
            new = shape(np.concatenate([keep, torn[on | (lab == g)]]))
            if now <= new <= 1:
                now, on = new, on | (lab == g)
        return torn[on]

    def _around(self, keep, vt, u, half):
        """Lo que falta hasta llenar el dibujo: donde se encuentran los dos extremos de uno que da la vuelta, cada triángulo se
        pone desde los dos lados, desdoblándolo desde el vecino que ya está."""
        solid = np.nonzero(self.solid)[0]
        start, of = self._rings.t0, self._rings.tv

        def across(v, w, f):
            q = solid[np.intersect1d(of[start[v]:start[v + 1]], of[start[w]:start[w + 1]])]
            return [int(x) for x in q if x != f]

        spots, done, todo = {}, {}, []                                                       # sitios de cada punto; centros de cada triángulo
        e = np.stack([vt, np.roll(vt, -1, axis=1)], 2).reshape(-1, 2)
        k = np.sort(e, axis=1) @ [len(u) + 1, 1]
        _q, inv, cnt = np.unique(k, return_inverse=True, return_counts=True)
        for x in np.nonzero(cnt[inv.reshape(-1)] == 1)[0]:                                   # los lados del borde de lo ya puesto
            i, j = u[e[x]]
            if (np.minimum(i, j) > half).any() or (np.maximum(i, j) < -half).any():
                continue
            f, m = int(keep[x // 3]), x % 3
            v, w = int(self.wt[f, m]), int(self.wt[f, (m + 1) % 3])
            todo += [(g, {v: i, w: j}) for g in across(v, w, f)]
            spots.setdefault(v, []).append(i)
            spots.setdefault(w, []).append(j)
        if todo:
            c = u[vt]
            for f in np.nonzero(((c.min(axis=1) <= half) & (c.max(axis=1) >= -half)).all(axis=1))[0]:
                done[int(keep[f])] = [c[f].mean(axis=0)]
        box = 2 * half
        gap = Patch(self, keep, u[vt], tuple(box)).raster(max(0.5, box.max() / 300)) < 0      # lo que falta por cubrir; se va tachando
        px = np.array(gap.shape[::-1]) / box

        def misses(tri):
            """Si ese triángulo cubre algo que falta; lo tacha."""
            q = np.column_stack([tri[:, 0] + half[0], half[1] - tri[:, 1]]) * px - 0.5        # en cuadros, con el centro en el entero
            lo = np.maximum(np.floor(q.min(axis=0)).astype(int), 0)
            hi = np.minimum(np.ceil(q.max(axis=0)).astype(int) + 1, gap.shape[::-1])
            if (hi <= lo).any():
                return False
            part = gap[lo[1]:hi[1], lo[0]:hi[0]]
            if not part.any():
                return False
            x, y = np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1])[:, None]
            s = [(q[m - 1, 0] - q[m, 0]) * (y - q[m, 1]) - (q[m - 1, 1] - q[m, 1]) * (x - q[m, 0]) for m in range(3)]
            inside = (np.minimum(np.minimum(s[0], s[1]), s[2]) >= -1e-9) | (np.maximum(np.maximum(s[0], s[1]), s[2]) <= 1e-9)
            if inside.any() and not (part & inside).any():
                return False
            part &= ~inside
            return True

        out_f, out_c, k = [], [], 0
        while k < len(todo) and len(out_f) < MORE:                                           # de lo que da vueltas y vueltas, basta con saber que no cabe
            f, known = todo[k]
            k += 1
            v = self.wt[f].tolist()
            (n,) = [m for m in range(3) if v[m] not in known]
            i, j = (n + 1) % 3, (n + 2) % 3
            flat = self.flat(np.array([f]))[0]
            pi, pj = known[v[i]], known[v[j]]
            z = complex(*(pj - pi)) / complex(*(flat[j] - flat[i]))
            z = complex(*(flat[n] - flat[i])) * z / max(abs(z), 1e-30)
            new = pi + np.array([z.real, z.imag])
            size = np.linalg.norm(flat - np.roll(flat, 1, axis=0), axis=1).max()
            same = min(spots.get(v[n], ()), key=lambda s: np.linalg.norm(s - new), default=None)
            seen = same is not None and np.linalg.norm(same - new) < 0.35 * size
            tri = np.empty((3, 2))
            tri[n], tri[i], tri[j] = same if seen else new, pi, pj
            if (tri.min(axis=0) > half).any() or (tri.max(axis=0) < -half).any():
                continue
            mid = tri.mean(axis=0)
            if any(np.linalg.norm(mid - m) < 0.35 * size for m in done.get(f, ())):
                continue
            if not misses(tri):
                continue
            done.setdefault(f, []).append(mid)
            if not seen:
                spots.setdefault(v[n], []).append(new)
            out_f.append(f)
            out_c.append(tri)
            for m in (i, j):
                todo += [(g, {v[n]: tri[n], v[m]: tri[m]}) for g in across(v[n], v[m], f)]
        return np.array(out_f, np.int64), np.array(out_c, float).reshape(-1, 3, 2)


# ------------------------------------------------------------------ relajar
def _best_turn(x: np.ndarray, u: np.ndarray, w=None) -> np.ndarray:
    """El giro (sin espejo) que mejor lleva cada triángulo `x` a `u`: (n, 2, 2)."""
    a, b = x - np.roll(x, -1, axis=1), u - np.roll(u, -1, axis=1)
    k = np.ones(a.shape[:2]) if w is None else w
    c = np.sum(k * np.sum(a * b, axis=2), axis=1)
    s = np.sum(k * (a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]), axis=1)
    m = np.maximum(np.hypot(c, s), 1e-30)
    c, s = c / m, s / m
    return np.stack([np.stack([c, -s], -1), np.stack([s, c], -1)], 1)


def _relax(u: np.ndarray, t: np.ndarray, x: np.ndarray, rounds: int = 40) -> np.ndarray:
    """Mueve los puntos en el plano para que cada triángulo se parezca lo más posible al suyo de verdad (`x`, tumbado):
    por turnos, el giro de cada uno y los puntos (ARAP con gradiente conjugado, sin matrices)."""
    n = len(u)
    e = np.roll(x, -1, axis=1) - x
    area = np.abs(e[:, 0, 0] * e[:, 1, 1] - e[:, 0, 1] * e[:, 1, 0])
    w = np.empty((len(t), 3))
    for k in range(3):                                                                       # la cotangente del ángulo de enfrente
        w[:, k] = -np.sum(e[:, (k + 1) % 3] * e[:, (k + 2) % 3], axis=1) / np.maximum(area, 1e-12) / 2
    w = np.clip(w, 0.05, 10.0)
    a, b = t.reshape(-1), np.roll(t, -1, axis=1).reshape(-1)
    way = np.where(a < b, 1.0, -1.0)
    key, side = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_inverse=True)      # cada lado, una vez
    side = side.reshape(-1)
    i, j, ww = key // n, key % n, np.bincount(side, w.reshape(-1))
    diag = np.bincount(i, ww, n) + np.bincount(j, ww, n)

    def lap(v):
        q = ww[:, None] * (v[i] - v[j])
        return np.stack([np.bincount(i, q[:, k], n) - np.bincount(j, q[:, k], n) for k in (0, 1)], 1)

    # lo que tarda en repartirse es lo grande: se resuelve aparte, de golpe, entre unos cientos de grupos de puntos vecinos
    size = max(float(np.ptp(u, axis=0).max()), 1e-9)
    cell = size / 18
    _g, grp = np.unique(np.floor((u - u.min(axis=0)) / cell) @ [1000.0, 1.0], return_inverse=True)
    grp = grp.reshape(-1)
    m = int(grp.max()) + 1
    big = np.bincount(grp, diag, m) * np.eye(m) - np.bincount(grp[i] * m + grp[j], ww, m * m).reshape(m, m) - np.bincount(grp[j] * m + grp[i], ww, m * m).reshape(m, m)
    big = np.linalg.pinv(big, hermitian=True)

    def near(r):
        s = np.stack([np.bincount(grp, r[:, k], m) for k in (0, 1)], 1)
        return r / diag[:, None] + (big @ s)[grp]

    left = 100 if rounds < 40 else STEPS                                                     # un dibujo que no cabe no acaba nunca de asentarse: se corta y se ve en rojo
    for _ in range(rounds):
        r = _best_turn(x, u[t], w)
        q = (w[..., None] * np.einsum("nij,nkj->nki", r, -e)).reshape(-1, 2) * way[:, None]
        q = np.stack([np.bincount(side, q[:, k]) for k in (0, 1)], 1)
        rhs = np.stack([np.bincount(i, q[:, k], n) - np.bincount(j, q[:, k], n) for k in (0, 1)], 1)
        old, res = u, rhs - lap(u)
        z = near(res)
        d, rz = z.copy(), np.sum(res * z, axis=0)
        stop = np.maximum(1e-4 * rz, 1e-12 * size * size)
        for _k in range(200):
            if (rz <= stop).all() or left <= 0:
                break
            left -= 1
            ad = lap(d)
            al = rz / np.maximum(np.sum(d * ad, axis=0), 1e-30)
            u = u + al * d
            res = res - al * ad
            z = near(res)
            new = np.sum(res * z, axis=0)
            d = z + d * (new / np.maximum(rz, 1e-30))
            rz = new
        if left <= 0 or np.abs(u - old).max() < 1e-5 * size:
            break
    return u


# ------------------------------------------------------------------ lo extendido
class Patch:
    """El dibujo sobre la superficie: `faces` (triángulos, alguno dos veces si da la vuelta) y `at` (n, 3, 2), el punto del dibujo,
    en mm, de cada esquina."""

    def __init__(self, surface: Surface, faces: np.ndarray, at: np.ndarray, size: tuple[float, float]):
        self.surface, self.faces, self.at, self.size = surface, faces, at, size

    def jacobian(self, surface: Surface | None = None) -> np.ndarray:
        """Por triángulo, cuánto y hacia dónde estira la piel el dibujo: (n, 2, 2), con la piel tumbada."""
        x = (surface or self.surface).flat(self.faces)
        a = np.stack([self.at[:, 1] - self.at[:, 0], self.at[:, 2] - self.at[:, 0]], axis=2)
        b = np.stack([x[:, 1] - x[:, 0], x[:, 2] - x[:, 0]], axis=2)
        det = a[:, 0, 0] * a[:, 1, 1] - a[:, 0, 1] * a[:, 1, 0]
        det = np.where(np.abs(det) < 1e-12, np.copysign(1e-12, det), det)
        inv = np.stack([np.stack([a[:, 1, 1], -a[:, 0, 1]], -1), np.stack([-a[:, 1, 0], a[:, 0, 0]], -1)], 1) / det[:, None, None]
        return b @ inv

    def stretch(self, surface: Surface | None = None) -> np.ndarray:
        """(n, 2): lo que más y lo que menos se estira cada triángulo. 1 = igual; 1.1 = un 10 % más largo."""
        return np.linalg.svd(self.jacobian(surface), compute_uv=False)

    def folded(self) -> np.ndarray:
        """Los triángulos del revés: ahí el dibujo se dobla sobre sí mismo."""
        a, b = self.at[:, 1] - self.at[:, 0], self.at[:, 2] - self.at[:, 0]
        x = self.surface.flat(self.faces)                                                    # los de un objeto reflejado van al revés
        k = np.sign(x[:, 1, 0] * x[:, 2, 1])
        return k * (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) <= 0

    def raster(self, step: float) -> np.ndarray:
        """Qué triángulo (índice en `faces`) cae en cada cuadro de `step` mm del dibujo, desde arriba a la izquierda; −1 = ninguno."""
        w, h = self.size
        wide, tall = max(1, round(w / step)), max(1, round(h / step))
        out = np.full(wide * tall, -1, np.int64)
        if len(self.faces):
            c = (self.at * [1, -1] + [w / 2, h / 2]) * [wide / w, tall / h]
            c = np.clip(c, -1e6, 1e6)
            lo, hi = c.min(axis=1), c.max(axis=1)
            inside = np.nonzero((hi > 0).all(axis=1) & (lo < [wide, tall]).all(axis=1))[0]
            pad = int(max(0, math.ceil(max(-lo[inside].min(initial=0), (hi[inside] - [wide, tall]).max(initial=0))))) + 1
            full = wide + 2 * pad                                                            # con borde: `atlas.pixels` no recorta
            for f, at, _b in A.pixels(c[inside] + pad, full):
                x, y = at % full - pad, at // full - pad
                ok = (x >= 0) & (x < wide) & (y >= 0) & (y < tall)
                out[(y * wide + x)[ok]] = inside[f[ok]]
        return out.reshape(tall, wide)

    def length(self, a, b, surface: Surface | None = None, n: int = 400) -> float:
        """Lo que mide sobre la piel la línea del dibujo que va de `a` a `b` (mm del dibujo). NaN si se sale."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        q = a + (b - a) * ((np.arange(n) + 0.5) / n)[:, None]
        f, _bar = self.find(q)
        if (f < 0).any():
            return math.nan
        return float(np.linalg.norm(np.einsum("nij,j->ni", self.jacobian(surface)[f], (b - a) / n), axis=1).sum())

    def find(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(índice en `faces`, baricéntricas) del triángulo en que cae cada punto del dibujo; −1 = ninguno."""
        q = np.asarray(q, float).reshape(-1, 2)
        out, bar = np.full(len(q), -1, np.int64), np.zeros((len(q), 3))
        a, e1, e2 = self.at[:, 0], self.at[:, 1] - self.at[:, 0], self.at[:, 2] - self.at[:, 0]
        det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        det = np.where(np.abs(det) < 1e-14, 1e-14, det)
        for k, x in enumerate(q):
            d = x - a
            s = (d[:, 0] * e2[:, 1] - d[:, 1] * e2[:, 0]) / det
            t = (e1[:, 0] * d[:, 1] - e1[:, 1] * d[:, 0]) / det
            m = np.minimum(np.minimum(s, t), 1 - s - t)
            i = int(np.argmax(m)) if len(m) else 0
            if len(m) and m[i] > -1e-6:
                out[k], bar[k] = i, (1 - s[i] - t[i], s[i], t[i])
        return out, bar

    def point(self, xy, surface: Surface | None = None) -> np.ndarray | None:
        """Dónde está, sobre la piel, ese punto del dibujo."""
        f, bar = self.find(np.asarray([xy], float))
        s = surface or self.surface
        return None if f[0] < 0 else bar[0] @ s.p[s.wt[self.faces[f[0]]]]


def from_scene(sc: dict, no_data: dict | None = None, only=None) -> Surface:
    """La superficie de lo que se ve en una escena de `render3d.scene`, en mm del mundo y sin el fondo. `no_data`:
    {(objeto, primitiva): un sí o no por triángulo}. `only`: solo esos objetos."""
    from render3d import scene as SC
    wm, pos, tri, bad, sign, parts, v0, t0 = SC.world_matrices(sc), [], [], [], [], [], 0, 0
    for nd in SC.visible_nodes(sc):
        if nd["mesh"] not in sc["meshes"] or nd.get("role") == "backdrop" or (only is not None and nd["id"] not in only):
            continue
        m = wm[nd["id"]]
        for k, p in enumerate(sc["meshes"][nd["mesh"]]["prims"]):
            if not len(p["tri"]):
                continue
            pos.append(p["pos"] @ m[:3, :3].T + m[:3, 3])
            tri.append(p["tri"] + v0)
            mask = (no_data or {}).get((nd["id"], k))
            bad.append(np.zeros(len(p["tri"]), bool) if mask is None else np.asarray(mask, bool))
            sign.append(np.full(len(p["tri"]), -1.0 if np.linalg.det(m[:3, :3]) < 0 else 1.0))
            parts.append({"node": nd["id"], "prim": k, "v0": v0, "t0": t0, "nv": len(p["pos"]), "nt": len(p["tri"])})
            v0, t0 = v0 + len(p["pos"]), t0 + len(p["tri"])
    if not pos:
        raise SurfaceError("El modelo no tiene superficie donde colocar nada.")
    return Surface(np.concatenate(pos), np.concatenate(tri), np.concatenate(bad), parts, np.concatenate(sign))
