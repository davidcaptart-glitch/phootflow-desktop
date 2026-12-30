"""Calcula los casos de `validation` con el motor de verdad: las mismas funciones que una pieza de la persona, con su mallador y sus elementos (D-552).
`python -m engineering.battery` rellena docs/engineering_validacion.md. Tarda unos minutos."""
from __future__ import annotations

import math
import sys
import time

import numpy as np

import engineering.mesher as MS
import engineering.solver as S
import engineering.strength as ST
import engineering.validation as V

E, NU = V.E, V.NU


def prism(ring, h: float, holes=()) -> tuple[np.ndarray, np.ndarray]:
    """Un contorno levantado `h` mm, como superficie cerrada."""
    import manifold3d as MF
    q = MF.CrossSection([list(map(tuple, np.asarray(r, float))) for r in (ring, *holes)]).extrude(h).to_mesh64()
    return np.asarray(q.vert_properties)[:, :3].astype(float), np.asarray(q.tri_verts).astype(np.int64)


def circle(r: float, n: int, t0=0.0, t1=2 * math.pi, ry: float | None = None, close=False) -> np.ndarray:
    a = np.linspace(t0, t1, n + close, endpoint=bool(close))
    return np.c_[r * np.cos(a), (ry or r) * np.sin(a)]


class Part:
    """Una pieza mallada y sus caras, buscadas por dónde están."""

    def __init__(self, pos, tri, edge: float):
        p, t = MS.tets(pos, tri, edge)
        self.mesh = S.make_mesh(p, t)
        self.f, self.c, self.n, self.a = S.outer(self.mesh)

    def faces(self, test) -> np.ndarray:
        got = self.f[test(self.c.T, self.n.T)]
        if not len(got):
            raise LookupError("no hay ninguna cara ahí")
        return got

    def solve(self, fixed, loads) -> S.Solved:
        return S.solve(self.mesh, E, NU, fixed, loads)


def pull(v):
    v = np.asarray(v, float)
    return lambda x, _n: np.multiply.outer(v, np.ones(x.shape[1:]))


def push(p: float):
    return lambda _x, n: -p * n


def box(a, b, h, edge) -> Part:
    return Part(*prism([(0, 0), (a, 0), (a, b), (0, b)], h), edge)


def patch(_k=1.0) -> dict:
    """Se impone en todo el borde el movimiento de un estirado igual: por dentro tiene que salir exacto en todas partes."""
    m = box(10, 10, 10, 3.5)
    how = lambda x: np.array([10 / E * x[0], -NU * 10 / E * x[1], -NU * 10 / E * x[2]])
    s = m.solve([(m.f, (0, 1, 2), how)], []).stress
    want = np.array([10.0, 0, 0, 0, 0, 0])
    k = np.unravel_index(np.abs(s - want).argmax(), s.shape)
    return {"parche": 10.0 + abs(float(s[k] - want[k[1]]))}


def bar(k=1.0) -> dict:
    m = box(100, 10, 10, 3.0 * k)
    at = lambda i, v: m.faces(lambda c, n: (np.abs(c[i] - v) < 1e-6) & (np.abs(n[i]) > .9))
    d = m.solve([(at(0, 0), (0,), 0), (at(1, 0), (1,), 0), (at(2, 0), (2,), 0)], [(at(0, 100), pull([10, 0, 0]))])
    end = np.abs(m.mesh.p[0] - 100) < 1e-6
    return {"barra-tension": S.at_points(d, [50, 5, 5])[0, 0], "barra-alarga": float(d.move[end, 0].mean())}


def beam(k=1.0) -> dict:
    m = box(200, 20, 10, 4.0 * k)
    at = lambda v: m.faces(lambda c, n: (np.abs(c[0] - v) < 1e-6) & (np.abs(n[0]) > .9))
    d = m.solve([(at(0), (0, 1, 2), 0)], [(at(200), pull([0, -.5, 0]))])
    end = np.abs(m.mesh.p[0] - 200) < 1e-6
    return {"viga-tension": S.at_points(d, [100, 20, 5])[0, 0], "viga-dobla": -float(d.move[end, 1].mean())}


def hole(k=1.0) -> dict:
    """Un cuarto de la placa; el estado es de deformación libre en el grueso: caras de arriba y abajo sueltas."""
    far, h = 20.0, 2.0
    ring = np.vstack([[(5, 0), (far, 0), (far, far), (0, far)], circle(5, 48, math.pi / 2, 0, close=True)[:-1]])
    m = Part(*prism(ring[::1], h), 1.3 * k)
    at = lambda i, v: m.faces(lambda c, n: (np.abs(c[i] - v) < 1e-6) & (np.abs(n[i]) > .9))

    def edge(x, n):
        r, t = np.hypot(x[0], x[1]), np.arctan2(x[1], x[0])
        q = (5 / r) ** 2
        c, s, c2, s2 = np.cos(t), np.sin(t), np.cos(2 * t), np.sin(2 * t)
        rr, tt, rt = 5 * (1 - q) + 5 * (1 - 4 * q + 3 * q * q) * c2, 5 * (1 + q) - 5 * (1 + 3 * q * q) * c2, -5 * (1 + 2 * q - 3 * q * q) * s2
        xx, yy, xy = rr * c * c + tt * s * s - 2 * rt * s * c, rr * s * s + tt * c * c + 2 * rt * s * c, (rr - tt) * s * c + rt * (c * c - s * s)
        return np.array([xx * n[0] + xy * n[1], xy * n[0] + yy * n[1], 0 * n[0]])
    d = m.solve([(at(0, 0), (0,), 0), (at(1, 0), (1,), 0), (at(2, 0), (2,), 0)], [(at(0, far), edge), (at(1, far), edge)])
    return {"agujero": S.at_points(d, [0, 5, h / 2])[0, 0]}


def tube(k=1.0) -> dict:
    h = 20.0
    ring = np.vstack([circle(100, 72, 0, math.pi / 2, close=True), circle(50, 60, math.pi / 2, 0, close=True)])
    m = Part(*prism(ring, h), 8.0 * k)
    at = lambda i, v: m.faces(lambda c, n: (np.abs(c[i] - v) < 1e-6) & (np.abs(n[i]) > .9))
    inner = m.faces(lambda c, n: (np.hypot(c[0], c[1]) < 55) & (np.abs(n[2]) < .5) & (c[0] * n[0] + c[1] * n[1] < 0) & (np.minimum(c[0], c[1]) > 1e-6))
    d = m.solve([(at(0, 0), (0,), 0), (at(1, 0), (1,), 0), (at(2, 0), (2,), 0), (at(2, h), (2,), 0)], [(inner, push(10))])
    p = m.mesh.p
    on = (np.abs(np.hypot(p[0], p[1]) - 50) < .05)
    t = np.arctan2(p[1, on], p[0, on])
    s, u = d.stress[on], d.move[on]
    hoop = s[:, 0] * np.sin(t) ** 2 + s[:, 1] * np.cos(t) ** 2 - 2 * s[:, 3] * np.sin(t) * np.cos(t)
    return {"tubo-tension": float(hoop.mean()), "tubo-abre": float((u[:, 0] * np.cos(t) + u[:, 1] * np.sin(t)).mean())}


def ball(k=1.0) -> dict:
    """Un octavo de la esfera."""
    import manifold3d as MF
    m = MF.Manifold.sphere(100, 96) - MF.Manifold.sphere(50, 96)
    m = m ^ MF.Manifold.cube([200, 200, 200])
    q = m.to_mesh64()
    m = Part(np.asarray(q.vert_properties)[:, :3].astype(float), np.asarray(q.tri_verts).astype(np.int64), 11.0 * k)
    at = lambda i: m.faces(lambda c, n: (np.abs(c[i]) < 1e-6) & (n[i] < -.9))
    inner = m.faces(lambda c, n: (np.linalg.norm(c, axis=0) < 55) & ((c * n).sum(0) < 0) & (c.min(0) > 1e-6))
    d = m.solve([(at(i), (i,), 0) for i in range(3)], [(inner, push(10))])
    p = m.mesh.p.T
    r = np.linalg.norm(p, axis=1)
    on = np.abs(r - 50) < .15
    e, s = p[on] / r[on, None], d.stress[on]
    rad = (s[:, :3] * e ** 2).sum(1) + 2 * (s[:, 3] * e[:, 0] * e[:, 1] + s[:, 4] * e[:, 1] * e[:, 2] + s[:, 5] * e[:, 2] * e[:, 0])
    return {"esfera": float(((s[:, :3].sum(1) - rad) / 2).mean())}


def le10(k=1.0) -> dict:
    """Un cuarto de la placa. Los dos cortes solo resbalan; el borde de fuera no se mueve de lado y, a media altura, tampoco sube."""
    h = 600.0
    out, inn = circle(3250, 56, 0, math.pi / 2, 2750, True), circle(2000, 44, math.pi / 2, 0, 1000, True)
    pos, tri = prism(np.vstack([out, inn]), h)
    m = Part(pos, tri, 200.0 * k)
    at = lambda i, v: m.faces(lambda c, n: (np.abs(c[i] - v) < 1e-3) & (np.abs(n[i]) > .9))
    rim = m.faces(lambda c, n: (np.abs(n[2]) < .5) & (c[0] * n[0] / 3250 ** 2 + c[1] * n[1] / 2750 ** 2 > 0) & (c[0] > 1) & (c[1] > 1) & ((c[0] / 3250) ** 2 + (c[1] / 2750) ** 2 > .9))
    return {"le10": _le10(m, at, rim, h, 200.0 * k / 3)}


def _le10(m, at, rim, h, band) -> float:
    """La línea de media altura que no sube: los puntos del borde a menos de un tercio de tetraedro de ella (el mallador no deja puntos justo encima)."""
    s = S.solve(m.mesh, E, NU, [(at(0, 0), (0,), 0), (at(1, 0), (1,), 0), (rim, (0, 1), 0)], [(at(2, h), pull([0, 0, -1]))], line=(rim, 2, h / 2, band))
    return float(S.at_points(s, [2000, 0, h])[0, 1])


ALL = (patch, bar, beam, hole, tube, ball, le10)


MESHES = tuple(1 / ST.FINER ** i for i in range(3))


def run(tell=lambda *_a: None) -> dict:
    """Las tres cifras de cada caso, una por malla. Nunca se elige la que mejor queda: cuenta siempre la última."""
    steps: dict[str, list[float]] = {}
    for fn in ALL:
        t, mine = time.time(), {}
        for k in MESHES if fn is not patch else (1.0,):
            for i, v in fn(k).items():
                mine.setdefault(i, []).append(float(v))
        steps.update(mine)
        for i, vs in mine.items():
            c = next(c for c in V.CASES if c.id == i)
            tell(f"{i}: {', '.join(f'{v:.6g}' for v in vs)} · tiene que dar {c.expected():.6g} · error {V.error(c, vs[-1]) * 100:.4f} % · tope {c.limit * 100:g} % · "
                 f"{'pasa' if V.passes(c, vs[-1]) else 'NO PASA'} · {time.time() - t:.0f} s")
    return steps


def warnings() -> dict:
    """Los casos en los que acertar es avisar: pasan por el mismo camino que una pieza de la persona."""
    steel = {"young": E, "poisson": NU, "limit": 1e6}
    out = {}
    corner = prism([(0, 0), (60, 0), (60, 12), (12, 12), (12, 60), (0, 60)], 12)
    at = lambda part, test: [int(k) for k in np.flatnonzero(test(part[0][part[1]].mean(1), MS.normals(*part)[0]))[:1]]
    beam_ = prism([(0, 0), (100, 0), (100, 10), (0, 10)], 10)
    hold = lambda part, test: [{"seed": k} for k in at(part, test)]
    r = ST.study(*corner, steel, hold(corner, lambda c, n: c[:, 1] > 59.9), [{**hold(corner, lambda c, n: c[:, 0] > 59.9)[0], "force": [0, -500, 0]}])
    out["esquina"] = not r["verdict"].ok and not r["rest"].ok
    r = ST.study(*beam_, steel, hold(beam_, lambda c, n: c[:, 0] < .1), [{**hold(beam_, lambda c, n: c[:, 0] > 99.9)[0], "force": [0, -100, 0]}])
    out["empotrado"] = not r["verdict"].ok
    r = ST.study(*beam_, steel, hold(beam_, lambda c, n: c[:, 0] < .1), [{"point": [50, 10, 5], "force": [0, -100, 0]}])
    out["punta"] = not r["verdict"].ok
    try:
        ST.study(*beam_, steel, [], [{**hold(beam_, lambda c, n: c[:, 0] > 99.9)[0], "force": [0, -100, 0]}])
        out["suelta"] = False
    except (S.Loose, ValueError):
        out["suelta"] = True
    return out


if __name__ == "__main__":
    for name in sys.argv[1:]:
        fn = globals()[name.split("=")[0]]
        t = time.time()
        print(fn(float(name.split("=")[1])) if "=" in name else fn(), round(time.time() - t, 1), "s", flush=True)
    if not sys.argv[1:]:
        steps = run(lambda s: print(s, flush=True))
        warn = warnings()
        print(warn, flush=True)
        with open(V.DOC, "w", encoding="utf-8", newline="\n") as f:
            f.write(V.page({**{i: v[-1] for i, v in steps.items()}, **warn}, S.VERSION, steps))
