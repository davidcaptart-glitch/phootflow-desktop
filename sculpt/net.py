"""Un contorno relleno con una red plana de triángulos casi iguales, que es de donde nacen el frente y la espalda.

Se parte de una red de triángulos equiláteros de lado `h`; los nudos que caen junto al contorno se llevan a él, los
triángulos que lo cruzan se cortan por ahí y las esquinas del dibujo se respetan. Lo más fino que `h` no cabe en la red:
`lost` dice en qué parte no coinciden la red y el dibujo, para afinar o avisar en vez de callarlo.
"""
from __future__ import annotations

import numpy as np

from . import mesh as M
from .outline import Outline
from .outline import fill as fill_rings

SNAP = 0.35                      # parte de `h` a la que un nudo se lleva al contorno
MAX_NODES = 4_000_000


class TooThin(ValueError):
    pass


def signed_areas(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])) / 2


def _lattice(o: Outline, h: float, axis: float | None):
    dy = h * np.sqrt(3) / 2
    cx = (o.lo[0] + o.hi[0]) / 2 if axis is None else float(axis)
    # simétrica respecto a cx, para que lo que es igual a los dos lados salga igual
    nx = int(np.ceil(max(o.hi[0] - cx, cx - o.lo[0]) / h)) + 2
    ny = int(np.ceil((o.hi[1] - o.lo[1]) / dy)) + 4
    w = 2 * nx + 1
    if w * ny > MAX_NODES:
        raise ValueError("El detalle pedido es demasiado fino para el tamaño de esta parte")
    j, i = np.mgrid[0:ny, 0:w]
    x = cx + (i - nx) * h + (j % 2) * h / 2
    y = o.lo[1] + (j - 1.5) * dy
    p = np.column_stack([x.reshape(-1), y.reshape(-1)])
    a = (j * w + i)[:-1, :-1].reshape(-1)
    odd = (j[:-1, :-1] % 2).reshape(-1) == 1
    b, c, d = a + 1, a + w, a + w + 1
    t = np.vstack([np.column_stack([a, b, np.where(odd, d, c)]),
                   np.column_stack([np.where(odd, a, b), d, c])])
    return p, t


def _cut(p, s, d, t, o: Outline, h: float):
    """La parte de dentro de los triángulos. `s` = 1 dentro, 0 en el contorno, −1 fuera."""
    st = s[t]
    keep = (st >= 0).all(axis=1)
    zero = keep & (st == 0).all(axis=1)
    if zero.any():
        k = np.nonzero(zero)[0]
        keep[k[~o.inside(p[t[k]].mean(axis=1))]] = False
    out = [t[keep]]
    mix = t[(st < 0).any(axis=1) & (st > 0).any(axis=1)]
    if not len(mix):
        return p, np.vstack(out)
    e = np.vstack([mix[:, [0, 1]], mix[:, [1, 2]], mix[:, [2, 0]]])
    e = np.unique(np.sort(e[s[e[:, 0]] * s[e[:, 1]] < 0], axis=1), axis=0)
    a, b = e[:, 0], e[:, 1]
    x = p[a] + (p[b] - p[a]) * (np.abs(d[a]) / (np.abs(d[a]) + np.abs(d[b])))[:, None]
    n, base = len(p), len(p)
    key = a * n + b
    q = np.vstack([p, x])

    def cross(u, v):
        return base + np.searchsorted(key, np.minimum(u, v) * n + np.maximum(u, v))
    for r in range(3):                                    # cada forma, girada hasta su postura
        m = np.roll(mix, -r, axis=1)
        u, v, w = m[:, 0], m[:, 1], m[:, 2]
        su, sv, sw = s[u], s[v], s[w]
        k = (su > 0) & (sv < 0) & (sw < 0)
        out.append(np.column_stack([u[k], cross(u[k], v[k]), cross(u[k], w[k])]))
        k = (su > 0) & (sv == 0) & (sw < 0)
        out.append(np.column_stack([u[k], v[k], cross(u[k], w[k])]))
        k = (su > 0) & (sv < 0) & (sw == 0)
        out.append(np.column_stack([u[k], cross(u[k], v[k]), w[k]]))
        k = (su > 0) & (sv > 0) & (sw < 0)
        u, v, w = u[k], v[k], w[k]
        vw, wu = cross(v, w), cross(u, w)
        short = np.linalg.norm(q[u] - q[vw], axis=1) <= np.linalg.norm(q[v] - q[wu], axis=1)
        out += [np.column_stack([u, v, np.where(short, vw, wu)]), np.column_stack([np.where(short, u, v), vw, wu])]
    return q, np.vstack(out)


def split_fans(p: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Un punto donde se tocan dos trozos solo por la punta pasa a ser dos: si no, la malla no sería una superficie."""
    lab = np.arange(3 * len(t))
    e = np.column_stack([t, np.roll(t, -1, axis=1)])      # lado k: de t[k] a t[k+1]
    lo, hi = np.minimum(e[:, :3], e[:, 3:]).reshape(-1), np.maximum(e[:, :3], e[:, 3:]).reshape(-1)
    order = np.argsort(lo * (len(p) + 1) + hi, kind="stable")
    k = (lo * (len(p) + 1) + hi)[order]
    same = np.nonzero(k[1:] == k[:-1])[0]
    a, b = order[same], order[same + 1]
    fa, ka, fb, kb = a // 3, a % 3, b // 3, b % 3
    pairs = np.vstack([np.column_stack([fa * 3 + ka, fb * 3 + (kb + 1) % 3]), np.column_stack([fa * 3 + (ka + 1) % 3, fb * 3 + kb])])
    while True:
        m = np.minimum(lab[pairs[:, 0]], lab[pairs[:, 1]])
        new = lab.copy()
        np.minimum.at(new, pairs[:, 0], m)
        np.minimum.at(new, pairs[:, 1], m)
        if np.array_equal(new, lab):
            break
        lab = new
    u, inv = np.unique(lab, return_inverse=True)
    return p[t.reshape(-1)[u]], inv.reshape(-1, 3)


def boundary_edges(t: np.ndarray, n: int) -> np.ndarray:
    """Los lados de un solo triángulo, en su sentido."""
    e = np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    k = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
    _u, inv, cnt = np.unique(k, return_inverse=True, return_counts=True)
    return e[cnt[inv.reshape(-1)] == 1]


def loops(p: np.ndarray, be: np.ndarray) -> list[np.ndarray]:
    """Los lados del borde, seguidos: una vuelta por contorno."""
    after, out = dict(be.tolist()), []
    while after:
        a, b = after.popitem()
        ring = [a]
        while b != a:
            ring.append(b)
            b = after.pop(b)
        out.append(p[ring])
    return out


def _untangle(p, safe, t, be) -> None:
    """Si dos trozos del borde han acabado cruzándose, vuelven a donde estaban en la red de partida, que no se cruza."""
    rings, back = None, np.zeros(len(p), bool)
    for _ in range(40):
        bad = np.unique(np.concatenate([be[M.line_cuts(p, be)].reshape(-1), t[signed_areas(p, t) <= 0].reshape(-1)]))
        if not len(bad):
            return
        if back[bad].all():                               # ya habían vuelto: también sus vecinos
            rings = rings or M.Rings(t, len(p))
            bad = np.unique(rings.verts(np.nonzero(back)[0])[0])
        back[bad] = True
        p[back] = safe[back]
    p[:] = safe


def _apart(p, t, rim, be, h: float) -> None:
    """Donde el dibujo se toca a sí mismo (dos trozos que se rozan, una punta que llega a otra), deja una rendija: si no,
    las dos superficies se tocarían."""
    gap, c = 0.05 * h, p[t].mean(axis=1)
    n = np.maximum(np.bincount(t.reshape(-1), minlength=len(p)), 1)
    for _ in range(6):
        v, at = M.close_points(p, be, gap)
        mid = np.column_stack([np.bincount(t.reshape(-1), np.repeat(c[:, k], 3), len(p)) for k in (0, 1)]) / n[:, None]
        into = mid[v] - p[v]
        v = np.unique(v[np.sum((at - p[v]) * into, axis=1) <= 1e-9 * h * h])       # el hueco queda por fuera
        if not len(v):
            return
        new, d = p.copy(), mid[v] - p[v]
        new[v] += d * (0.8 * gap / np.maximum(np.linalg.norm(d, axis=1), 1e-12))[:, None]
        M.no_flips(p, new, t, 1e-4 * h * h)
        p[:] = new
        c = p[t].mean(axis=1)


def _corners(p, t, rim, o: Outline, h: float) -> np.ndarray:
    """Lleva a cada esquina del dibujo el punto del borde más cercano. Devuelve los que quedan fijos."""
    fixed = np.zeros(len(p), bool)
    ids = np.nonzero(rim)[0]
    if not len(ids):
        return fixed
    of = M.Rings(t, len(p))
    for c in o.corners():
        k = ids[np.argmin(np.sum((p[ids] - c) ** 2, axis=1))]
        if fixed[k] or np.linalg.norm(p[k] - c) > 0.9 * h:
            continue
        tr, old = t[of.tris(np.array([k]))[0]], p[k].copy()
        p[k] = c
        if signed_areas(p, tr).min() < 0.02 * h * h:
            p[k] = old
        else:
            fixed[k] = True
    return fixed


def _even(p, t, rim, fixed, be, o: Outline, h: float, steps: int = 6) -> None:
    """Reparte los puntos: los de dentro al medio de sus vecinos, los del borde a lo largo de él. Ninguno da la vuelta."""
    e = M.edges(t)
    deg = np.bincount(e.reshape(-1), minlength=len(p))
    for _ in range(steps):
        avg = np.column_stack([np.bincount(e[:, 0], p[e[:, 1], k], len(p)) + np.bincount(e[:, 1], p[e[:, 0], k], len(p))
                               for k in (0, 1)]) / np.maximum(deg, 1)[:, None]
        side = np.column_stack([np.bincount(be[:, 0], p[be[:, 1], k], len(p)) + np.bincount(be[:, 1], p[be[:, 0], k], len(p))
                                for k in (0, 1)]) / 2
        new = p + 0.6 * (avg - p)
        r = np.nonzero(rim & ~fixed)[0]
        new[r], _d = o.nearest(p[r] + 0.6 * (side[r] - p[r]))
        far = np.linalg.norm(new - p, axis=1) > 0.5 * h
        new[far | fixed] = p[far | fixed]
        M.no_flips(p, new, t, 0.02 * h * h)
        p[:] = new


def split_edges(p: np.ndarray, t: np.ndarray, mark: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Parte por la mitad los lados de `mark` (parejas de puntos) y los triángulos que los tienen."""
    n = len(p)
    key = np.unique(np.minimum(mark[:, 0], mark[:, 1]) * n + np.maximum(mark[:, 0], mark[:, 1]))
    q = np.vstack([p, (p[key // n] + p[key % n]) / 2])

    def mid(u, v):
        k = np.minimum(u, v) * n + np.maximum(u, v)
        i = np.minimum(np.searchsorted(key, k), len(key) - 1)
        return np.where(key[i] == k, n + i, -1)
    m = np.column_stack([mid(t[:, 0], t[:, 1]), mid(t[:, 1], t[:, 2]), mid(t[:, 2], t[:, 0])])
    c = (m >= 0).sum(axis=1)
    out = [t[c == 0]]
    for r in range(3):
        a, b, d = (np.roll(t, -r, axis=1)[:, k] for k in range(3))
        ab, bd, da = (np.roll(m, -r, axis=1)[:, k] for k in range(3))
        k = (c == 1) & (ab >= 0)
        out += [np.column_stack([a, ab, d])[k], np.column_stack([ab, b, d])[k]]
        k = (c == 2) & (da < 0)
        out += [np.column_stack([ab, b, bd])[k], np.column_stack([a, ab, bd])[k], np.column_stack([a, bd, d])[k]]
    a, b, d, k = t[:, 0], t[:, 1], t[:, 2], c == 3
    out += [np.column_stack(z)[k] for z in ((a, m[:, 0], m[:, 2]), (m[:, 0], b, m[:, 1]), (m[:, 2], m[:, 1], d), m.T)]
    return q, np.vstack(out)


def fill(o: Outline, h: float, axis: float | None = None) -> dict:
    """{"p", "t", "rim" (puntos del borde), "h", "lost" (0 = la misma mancha que el dibujo)}. Triángulos antihorarios."""
    p, t = _lattice(o, h, axis)
    s = np.where(o.inside(p), 1, -1)
    f, d = o.nearest(p)
    on = d < SNAP * h
    p, s = np.where(on[:, None], f, p), np.where(on, 0, s)
    q, t = _cut(p, s, d, t, o, h)
    t = t[signed_areas(q, t) > 1e-6 * h * h]
    if not len(t):
        raise TooThin("Esta parte es más fina que el detalle: hace falta un detalle menor")
    used, inv = np.unique(t, return_inverse=True)
    p, t = split_fans(q[used], inv.reshape(-1, 3))
    be = boundary_edges(t, len(p))
    rim = np.zeros(len(p), bool)
    rim[be] = True
    safe = p.copy()
    ids = np.nonzero(rim)[0]
    foot, dist = o.nearest(p[ids])
    p[ids] = np.where((dist < 0.3 * h)[:, None], foot, p[ids])
    M.no_flips(safe, p, t, 0.02 * h * h)
    fixed = _corners(p, t, rim, o, h)
    _even(p, t, rim, fixed, be, o, h)
    _untangle(p, safe, t, be)
    _apart(p, t, rim, be, h)
    # un lado interior con las dos puntas en el borde se quedaría sin volumen: se le pone un punto en medio
    e, bk = M.edges(t), np.unique(np.minimum(be[:, 0], be[:, 1]) * len(p) + np.maximum(be[:, 0], be[:, 1]))
    thin = e[rim[e].all(axis=1) & ~np.isin(e[:, 0] * len(p) + e[:, 1], bk)]
    if len(thin):
        n = len(p)
        p, t = split_edges(p, t, thin)
        rim = np.concatenate([rim, np.zeros(len(p) - n, bool)])
    lone = rim[t].all(axis=1)                             # un triángulo suelto, todo borde
    if lone.any():
        c, n = p[t[lone]].mean(axis=1), len(p)
        k, x = np.arange(n, n + len(c)), t[lone]
        t = np.vstack([t[~lone]] + [np.column_stack([x[:, i], x[:, (i + 1) % 3], k]) for i in range(3)])
        p, rim = np.vstack([p, c]), np.concatenate([rim, np.zeros(len(c), bool)])
    ref, q, org = o.mask()
    lost = 1 - M.overlap(ref, fill_rings(loops(p, be), org, q, ref.shape[::-1]))
    return {"p": p, "t": t, "rim": rim, "h": float(h), "lost": lost}
