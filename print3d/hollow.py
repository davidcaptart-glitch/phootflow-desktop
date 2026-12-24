"""Vaciar una pieza dejando una pared, reforzarla por dentro y hacerle agujeros de salida (numpy + OpenCV, sin Qt).

    got = make(pos, tri, {"wall_mm": 2, "hole_mm": 3, "brace": {"kind": "diagonal", "cell_mm": 12, "thick_mm": 2}})
    # {"pos", "tri", "volume", "saved", "wall", "rooms": cuántos huecos, "holes": [...], "notes": [...], "ok": ¿tiene salida todo?}

Es una **receta**: la pieza original no cambia, y quitar el vaciado es olvidarla. Por fuera quedan sus triángulos de siempre, salvo donde
entra un agujero. La pared se mide después de hacerla (`wall`): es la más fina de verdad, no la pedida.

- `brace`: "columns" (columnas de pie) o "diagonal" (barras a 45°, que se sostienen solas al imprimir), cada `cell_mm`, de `thick_mm`.
  Da firmeza, pero cuánta no se calcula: aquí no hay kilos.
- `light` (de fábrica, sí): la piel de dentro con menos triángulos, sin adelgazar la pared.
- Agujeros: dos por hueco, uno abajo (junto a la plataforma, para que no haga ventosa) y otro lejos, para que entre aire. Los pone el
  programa si no se le dan (`holes`: [{"at": [x, y, z], "d": 3}]). Un hueco al que no se le encuentra salida deja `ok` en False.
- `solid`: [[x, y, z]…] dentro de los huecos que se dejan macizos. `extra`: agujeros que se suman a los del programa.
"""
from __future__ import annotations

import cv2
import numpy as np

from sculpt import mesh as M
from sculpt import remesh as RM
from sculpt.progress import beat, tick

from . import layers as L

KINDS = ("columns", "diagonal")
SIDES = 24
DROP_MM3 = 5.0                              # un hueco más pequeño no merece dos agujeros: se deja macizo


def depth(ins: np.ndarray, v: float, reach: float) -> np.ndarray:
    """mm desde cada cubo de dentro hasta el de fuera más cercano, exacto entre cubos y hasta `reach`; 0 fuera."""
    d2 = np.empty(ins.shape, np.float32)
    for k in range(ins.shape[2]):
        d2[:, :, k] = cv2.distanceTransform(np.ascontiguousarray(ins[:, :, k]).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE) ** 2
    d2 = np.minimum(d2, 1e9)
    out = d2.copy()
    for s in range(1, min(int(np.ceil(reach / v)) + 2, ins.shape[2])):
        beat()
        np.minimum(out[:, :, s:], d2[:, :, :-s] + s * s, out=out[:, :, s:])
        np.minimum(out[:, :, :-s], d2[:, :, s:] + s * s, out=out[:, :, :-s])
    return np.sqrt(out, out=out) * v


def _brace(shape, org, v: float, b: dict) -> np.ndarray:
    """Positivo dentro del refuerzo: mm hasta su superficie."""
    c, r = float(b["cell_mm"]), float(b["thick_mm"]) / 2
    x, y, z = (org[k] + v * np.arange(shape[k], dtype=np.float32) for k in range(3))
    x, y, z = x[:, None, None], y[None, :, None], z[None, None, :]

    def near(u):                                          # lejos de la línea más cercana
        return u - c * np.round(u / c)
    if b["kind"] == "columns":
        return np.broadcast_to(r - np.sqrt(near(x) ** 2 + near(y) ** 2), shape).astype(np.float32)
    best = np.full(shape, np.inf, np.float32)
    for u, w in ((x, y), (y, x)):
        for s in (1, -1):
            np.minimum(best, near(u - s * z) ** 2 / 2 + near(w) ** 2, out=best)
    return r - np.sqrt(best, out=best)


def clean_brace(b) -> dict | None:
    if not b:
        return None
    if b.get("kind") not in KINDS:
        raise ValueError("No conozco ese refuerzo")
    c, w = float(b.get("cell_mm") or 0), float(b.get("thick_mm") or 0)
    if not (w > 0 and c > 0):
        raise ValueError("Di cada cuánto va el refuerzo y su grosor")
    if c < 2 * w:
        raise ValueError("El refuerzo va tan junto que no deja hueco: sepáralo más o hazlo más fino")
    return {"kind": b["kind"], "cell_mm": c, "thick_mm": w}


def hollow(p: np.ndarray, t: np.ndarray, wall: float, brace: dict | None = None, v: float | None = None, solid=()) -> dict:
    """{"pos", "tri", "outer": cuántos triángulos son los de fuera, "rooms": [{"id", "mm3" aproximados}], "wall", "field", "org", "v"}; sin agujeros aún."""
    p, brace = np.asarray(p, float), clean_brace(brace)
    if not wall or wall <= 0:
        raise ValueError("Di cuánto grosor dejar en la pared")
    if not M.closed(t) or M.volume(p, t) <= 0:
        raise ValueError("Antes de vaciarla hay que arreglar la malla")
    thin = min([wall] + ([brace["thick_mm"]] if brace else []))
    v = L.pitch(p, v or thin / 1.8)
    if v > thin / 1.5:
        raise ValueError("Es una pieza muy grande para una pared tan fina: súbela")
    g = L.grid(p, t, v, (0.2113, 0.1571, 0.1239))
    tick(0.3)
    f = depth(g["in"], v, wall + 3 * v) - v / 2
    band = np.argwhere(g["in"] & (np.abs(f - wall) < 1.8 * v))
    f -= wall
    f[~g["in"]] = -wall
    sf = L.Exact(p, t, max(2 * v, (RM.surface_area(p, t) / 400_000) ** 0.5))
    if len(band):
        f[tuple(band.T)] = sf.at(g["org"] + v * band, k=6)[2] - wall
    tick(0.6)
    if brace:
        np.minimum(f, -_brace(f.shape, g["org"], v, brace), out=f)
    lab, n = L.regions(f > 0.3 * v)                       # un paso más estrecho que eso no deja salir nada
    size = np.bincount(lab.reshape(-1), minlength=n + 1) * v ** 3
    keep = np.append(False, size[1:] >= DROP_MM3)
    for x in solid:                                       # los que se han pedido macizos
        k = np.round((np.asarray(x, float) - g["org"]) / v).astype(int)
        lo = np.maximum(k - 3, 0)
        box = lab[tuple(slice(i, max(j + 4, 0)) for i, j in zip(lo, k))]
        at = np.argwhere(box)
        if len(at):
            keep[box[tuple(at[np.argmin(((at + lo - k) ** 2).sum(axis=1))])]] = False
    big = keep[lab]
    near = big.copy()
    for ax in range(3):
        a, b = np.moveaxis(near, ax, 0), np.moveaxis(big, ax, 0)
        a[1:] |= b[:-1]
        a[:-1] |= b[1:]
    f[(f > 0) & ~near] = -0.01 * v
    if not keep.any():
        raise ValueError("Con esa pared no queda hueco dentro: la pieza ya es así de fina")
    q, s = RM.level(f, g["org"], v)
    s = s[:, ::-1]                                        # la piel de dentro mira al hueco
    tick(0.8)
    near = float(sf.at(np.concatenate([q, q[s].mean(axis=1)]), k=8)[2].min())
    ids = np.nonzero(keep)[0]
    lab = np.where(big, lab, 0)
    rooms = [{"id": int(i), "mm3": float(size[i])} for i in sorted(ids, key=lambda i: -size[i])]
    return {"pos": np.vstack([p, q]), "tri": np.vstack([t, s + len(p)]), "outer": len(t), "rooms": rooms, "wall": near, "lab": lab, "org": g["org"], "v": v}


def _apart(c: np.ndarray, d: float, n: int = 24) -> list[list[float]]:
    """Hasta `n` sitios de la lista, en su orden, separados dos agujeros: por si el primero no se deja."""
    out = []
    while len(c) and len(out) < n:
        out.append(c[0].tolist())
        c = c[np.linalg.norm(c - c[0], axis=1) > 2 * d]
    return out


def lighten(h: dict, p: np.ndarray, t: np.ndarray, wall: float) -> dict:
    """El mismo vaciado con bastantes menos triángulos por dentro; los de fuera no se tocan. Si así la pared adelgaza o algo se cruza, menos."""
    from .check import cuts
    n = len(p)
    q, s = h["pos"][n:], h["tri"][h["outer"]:] - n
    if len(s) < 4000:
        return h
    sf = L.Exact(p, t, max(2 * h["v"], (RM.surface_area(p, t) / 400_000) ** 0.5))
    for part in (0.25, 0.5):
        r = RM.reduce({"pos": q, "rest": q, "mask": np.zeros(len(q)), "tri": s, "side": np.zeros(len(s), np.uint8)}, int(len(s) * part))
        a, f = r["pos"], r["tri"]
        near = float(sf.at(np.concatenate([a, a[f].mean(axis=1)]), k=8)[2].min())
        if near > min(h["wall"], wall) - 0.02 * wall and M.closed(f) and not len(cuts(a, f)):
            return {**h, "pos": np.vstack([p, a]), "tri": np.vstack([t, f + n]), "wall": near}
    return h


def drains(h: dict, d: float, wall: float) -> tuple[list[dict], list[int]]:
    """(dos sitios por hueco: abajo y lejos; los huecos a los que no se les ha encontrado ninguno)."""
    p, t = h["pos"], h["tri"][:h["outer"]]
    tri, own = RM.soup(p, t, max(d / 2, (RM.surface_area(p, t) / 150_000) ** 0.5))
    n = M.face_normals(p, t)
    n = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-300))[own]
    c = tri.mean(axis=1)
    a = np.cross(n, np.where(np.abs(n[:, 2:3]) < 0.9, [[0, 0, 1.0]], [[1.0, 0, 0]]))
    a /= np.linalg.norm(a, axis=1, keepdims=True)
    b = np.cross(n, a)

    def room(x):
        k = np.round((x - h["org"]) / h["v"]).astype(int)
        ok = ((k >= 0) & (k < h["lab"].shape)).all(axis=1)
        out = np.zeros(len(x), np.int64)
        out[ok] = h["lab"][tuple(k[ok].T)]
        return out
    deep = c - n * (wall + 1.5 * h["v"])
    which, fits = room(deep), np.ones(len(c), bool)
    for u in (a, -a, b, -b):                              # que quepa entero sobre el mismo hueco
        fits &= room(deep + u * d * 0.6) == which
    fits &= (which > 0) & (c[:, 2] > p[:, 2].min() + d * 0.6)
    out, lost = [], []
    for r in h["rooms"]:
        k = np.nonzero(fits & (which == r["id"]) & (np.abs(n[:, 2]) < 0.75))[0]
        if not len(k):
            k = np.nonzero(fits & (which == r["id"]) & (n[:, 2] > -0.75))[0]
        if not len(k):
            lost.append(r["id"])
            continue
        low = k[np.argsort(c[k, 2], kind="stable")]
        far = np.linalg.norm(c[k] - c[low[0]], axis=1)
        out.append({"room": r["id"], "at": c[low[0]].tolist(), "d": d, "or": _apart(c[low[1:]], d)})
        if far.max() > 2 * d:
            up = k[np.argsort(-far, kind="stable")]
            up = up[np.linalg.norm(c[up] - c[low[0]], axis=1) > 2 * d]
            out.append({"room": r["id"], "at": c[up[0]].tolist(), "d": d, "or": _apart(c[up[1:]], d)})
    return out, lost


class NoRoom(ValueError):
    """Ahí no cabe el agujero."""


def _hits(p, t, o, w) -> tuple[np.ndarray, np.ndarray]:
    """(a qué distancia corta cada cara la recta o + s·w, qué cara), en orden."""
    a, b, c = (p[t[:, k]] for k in range(3))
    e1, e2 = b - a, c - a
    h = np.cross(w, e2)
    det = np.sum(e1 * h, axis=1)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
    s = o - a
    u = np.sum(s * h, axis=1) * inv
    q = np.cross(s, e1)
    v = q @ w * inv
    ok &= (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
    d = np.sum(e2 * q, axis=1) * inv
    k = np.nonzero(ok)[0]
    k = k[np.argsort(d[k])]
    return d[k], k


def _split(pts: list, tris: list, live: list, f) -> tuple[list, list]:
    """Parte por el plano `f` las caras vivas y, con ellas, a sus vecinas: sin puntos sueltos en un lado. `live`: las que siguen dentro."""
    val: dict[int, float] = {}

    def side(i):
        if i not in val:
            x = f(pts[i])
            val[i] = 0.0 if abs(x) < 1e-7 else x
        return val[i]
    cut: dict[tuple, int] = {}
    for tr, on in zip(tris, live):
        if on:
            for i, j in ((tr[0], tr[1]), (tr[1], tr[2]), (tr[2], tr[0])):
                k = (min(i, j), max(i, j))
                a, b = side(k[0]), side(k[1])
                if a * b < 0 and k not in cut:
                    cut[k] = len(pts)
                    pts.append(pts[k[0]] + (pts[k[1]] - pts[k[0]]) * (a / (a - b)))
                    val[cut[k]] = 0.0
    out, now = [], []
    for tr, on in zip(tris, live):
        m = [cut.get((min(tr[k], tr[(k + 1) % 3]), max(tr[k], tr[(k + 1) % 3]))) for k in range(3)]
        n = sum(x is not None for x in m)
        if n == 0:
            new = [tr]
        elif n == 1:
            k = next(i for i in range(3) if m[i] is not None)
            a, b, c = tr[k], tr[(k + 1) % 3], tr[(k + 2) % 3]
            new = [(a, m[k], c), (m[k], b, c)]
        elif n == 2:
            k = next(i for i in range(3) if m[i] is None)             # el lado entero es a→b
            a, b, c = tr[k], tr[(k + 1) % 3], tr[(k + 2) % 3]
            x, y = m[(k + 1) % 3], m[(k + 2) % 3]
            new = [(x, c, y), (a, b, x), (a, x, y)]
        else:
            a, b, c = tr
            new = [(a, m[0], m[2]), (m[0], b, m[1]), (m[2], m[1], c), tuple(m)]
        for x in new:
            out.append(x)
            now.append(on and all(side(i) <= 0 for i in x))
    return out, now


def _rim(faces: list) -> list[int]:
    """El borde de un trozo de superficie, en el sentido de sus caras; `NoRoom` si no es uno solo."""
    e = {(a, b) for tr in faces for a, b in ((tr[0], tr[1]), (tr[1], tr[2]), (tr[2], tr[0]))}
    nxt = {}
    for a, b in e:
        if (b, a) not in e:
            if a in nxt:
                raise NoRoom("Ahí no cabe el agujero: la superficie se dobla")
            nxt[a] = b
    if not nxt:
        raise NoRoom("Ahí no cabe el agujero")
    out = [next(iter(nxt))]
    while (k := nxt.get(out[-1])) is not None and k != out[0] and len(out) <= len(nxt):
        out.append(k)
    if len(out) != len(nxt):
        raise NoRoom("Ahí no cabe el agujero: la pared no es lisa")
    return out


def drill(p: np.ndarray, t: np.ndarray, at, d: float, w=None, longest: float | None = None) -> tuple[np.ndarray, np.ndarray, float]:
    """Un agujero de `d` mm desde `at` (en la superficie) hasta el hueco. (puntos, caras, largo). `NoRoom` si no se puede ahí.

    Solo cambia las caras que toca; la malla sigue cerrada. `w`: hacia dónde va; sin él, derecho hacia dentro.
    """
    at = np.asarray(at, float)
    lo, hi = p[t].min(axis=1), p[t].max(axis=1)
    if w is None:
        near = np.nonzero(((lo < at + d) & (hi > at - d)).all(axis=1))[0]
        if not len(near):
            raise NoRoom("El agujero tiene que empezar en la superficie")
        a, b, c = (p[t[near, k]] for k in range(3))
        x = RM.on_triangle(np.repeat(at[None], len(near), axis=0), a, b, c)
        q = np.einsum("ij,ijk->ik", x, np.stack([a, b, c], axis=1))
        k = np.argmin(np.sum((q - at) ** 2, axis=1))
        w, at = -M.face_normals(p, t[near[k:k + 1]])[0], q[k]
    w = np.asarray(w, float) / np.linalg.norm(w)
    o = at - w * d
    s, face = _hits(p, t, o, w)
    into = np.sum(M.face_normals(p, t[face]) * w, axis=1) < 0
    k = np.nonzero(into & (s > d * 0.5) & (s < d * 1.5))[0]
    if not len(k) or k[0] + 1 >= len(s) or into[k[0] + 1]:
        raise NoRoom("El agujero tiene que empezar en la superficie")
    s0, s1, first, second = s[k[0]], s[k[0] + 1], int(face[k[0]]), int(face[k[0] + 1])
    if longest is not None and s1 - s0 > longest:
        raise NoRoom("Ahí la pared es demasiado gruesa para llegar al hueco")
    a = np.cross(w, [0, 0, 1.0] if abs(w[2]) < 0.9 else [1.0, 0, 0])
    a /= np.linalg.norm(a)
    b = np.cross(w, a)
    # solo lo que hay alrededor; las vecinas entran para partirse con las suyas
    q = p[t] - o
    x, y, z = q @ a, q @ b, q @ w
    r = d / 2
    out_r = r / np.cos(np.pi / SIDES) + 1e-6
    box = (x.min(axis=1) < out_r) & (x.max(axis=1) > -out_r) & (y.min(axis=1) < out_r) & (y.max(axis=1) > -out_r) & (z.max(axis=1) > s0 - d) & (z.min(axis=1) < s1 + d)
    on = np.zeros(len(p), bool)
    on[t[box].reshape(-1)] = True
    ring = on[t].any(axis=1)
    loc = np.nonzero(ring)[0]
    ids, inv = np.unique(t[loc], return_inverse=True)
    pts = [np.array(x) for x in p[ids]]
    tris = [tuple(int(i) for i in x) for x in inv.reshape(-1, 3)]
    live = box[loc].tolist()
    ang = 2 * np.pi * (np.arange(SIDES) + 0.5) / SIDES
    for h in ang:
        n = np.cos(h) * a + np.sin(h) * b
        off = float(n @ o) + r
        tris, live = _split(pts, tris, live, lambda x, n=n, off=off: float(n @ x) - off)
    inside = [k for k, x in enumerate(live) if x]
    P = np.array(pts)
    if not inside:
        raise NoRoom("Ahí no cabe el agujero")
    T = np.array([tris[k] for k in inside])
    _n, lab = M.components(T, len(P))
    S, F = _hits(P, T, o, w)
    loops, gone = [], np.zeros(len(tris), bool)
    for want in (s0, s1):
        if not len(S) or abs(S[i := int(np.argmin(np.abs(S - want)))] - want) > 1e-6:
            raise NoRoom("Ahí no cabe el agujero")
        mine = np.nonzero(lab[T[:, 0]] == lab[T[F[i], 0]])[0]
        gone[[inside[k] for k in mine]] = True
        n = M.face_normals(P, T[mine])
        if (np.abs(n @ w) < 0.15 * np.linalg.norm(n, axis=1))[np.linalg.norm(n, axis=1) > 1e-6].any():
            raise NoRoom("Ahí no cabe el agujero: se metería en la pared de al lado")
        loop = _rim([tris[inside[k]] for k in mine])
        g = np.array([P[k] for k in loop]) - o
        th = np.arctan2(g @ b, g @ a)
        loops.append((np.array(loop), th))
    if first == second:
        raise NoRoom("Ahí no cabe el agujero")

    def turn(loop, th, sense):
        """Desde la misma esquina, en ángulos que crecen."""
        if sense < 0:
            loop, th = loop[::-1], th[::-1]
        z0 = 2 * np.pi / SIDES
        k = int(np.argmin(np.abs((th - z0 + np.pi) % (2 * np.pi) - np.pi)))
        loop, th = np.roll(loop, -k), np.roll(th, -k)
        step = (np.diff(np.append(th, th[0])) + np.pi) % (2 * np.pi) - np.pi
        if step.min() < -1e-6 or abs(step.sum() - 2 * np.pi) > 1e-6:
            raise NoRoom("Ahí no cabe el agujero: la superficie está muy de lado")
        return np.append(loop, loop[0]), np.append(0, np.cumsum(step))

    def sense(th):
        return np.sign(((np.diff(np.append(th, th[0])) + np.pi) % (2 * np.pi) - np.pi).sum())
    (A, ta), (B, tb) = loops
    sa = sense(ta)
    if sa == 0 or sense(tb) != -sa:
        raise NoRoom("Ahí no cabe el agujero")
    A, ta = turn(A, ta, sa)
    B, tb = turn(B, tb, -sa)                              # el de dentro va al revés: se recorre como el de fuera
    i = j = 0
    wallf = []
    while i < len(A) - 1 or j < len(B) - 1:
        if j == len(B) - 1 or (i < len(A) - 1 and ta[i + 1] <= tb[j + 1]):
            wallf.append((A[i], A[i + 1], B[j]))
            i += 1
        else:
            wallf.append((B[j + 1], B[j], A[i]))
            j += 1
    if sa < 0:
        wallf = [x[::-1] for x in wallf]
    keep = [x for x, g in zip(tris, gone) if not g] + wallf
    new = np.append(ids, np.arange(len(p), len(p) + len(pts) - len(ids)))
    P2, T2 = np.vstack([p, P[len(ids):]]), np.vstack([t[~ring], new[np.array(keep, np.int64)]])
    used, inv = np.unique(T2, return_inverse=True)
    P2, T2 = P2[used], inv.reshape(-1, 3)
    if not M.closed(T2):
        raise NoRoom("Ahí no cabe el agujero")
    return P2, T2, float(s1 - s0)


def make(p: np.ndarray, t: np.ndarray, recipe: dict) -> dict:
    """La receta entera, comprobada."""
    p = np.asarray(p, float)
    wall, d = recipe.get("wall_mm"), recipe.get("hole_mm")
    h = hollow(p, t, wall, recipe.get("brace"), recipe.get("detail_mm"), recipe.get("solid") or ())
    if recipe.get("light", True):
        h = lighten(h, p, t, wall)
    solid, notes = M.volume(p, t), []
    if h["wall"] < wall - h["v"] * 0.25:
        notes.append(f"La pared más fina mide {h['wall']:.2f} mm".replace(".", ","))
    want, lost, done = recipe.get("holes"), [], []
    if want is None:
        if not d:
            raise ValueError("Di de qué ancho hacer los agujeros de salida")
        want, lost = drains(h, d, wall)
        want = [dict(x) for x in recipe.get("extra") or ()] + want
    q, s = h["pos"], h["tri"]
    for x in want:
        beat()
        wide, why = x.get("d") or d, None
        if not wide:
            raise ValueError("Di de qué ancho hacer los agujeros de salida")
        for at in [x["at"], *x.get("or", ())]:
            if any(np.linalg.norm(np.subtract(at, h["at"])) < (wide + h["d"]) * 0.75 for h in done):
                why = why or "Dos agujeros van demasiado juntos"
                continue
            try:
                q, s, far = drill(q, s, at, wide, x.get("dir"), longest=max(6 * wall, 3 * wide))
            except NoRoom as e:
                why = why or str(e)
                continue
            done.append({"at": list(at), "d": wide, "long": far, "room": x.get("room")})
            break
        else:
            notes.append(why)
    air = L.look(L.grid(q, s, h["v"]))
    if air["trapped"]:
        n = len(air["trapped"])
        notes.append("Queda un hueco sin salida: quita el refuerzo, sepáralo más o ponle un agujero" if n == 1 else
                     f"Quedan {n} huecos sin salida: quita el refuerzo, sepáralo más o ponles agujeros")
    each = [sum(x["room"] == k for x in done) for k in {x["room"] for x in done}]
    if 1 in each:
        notes.append("Hay huecos con un solo agujero: sin otro no entra aire y la resina sale mal")
    vol = M.volume(q, s)
    tick(1.0)
    return {"pos": q, "tri": s, "volume": vol, "saved": solid - vol, "wall": h["wall"], "holes": done, "cups": air["cups"], "trapped": air["trapped"],
            "rooms": len(h["rooms"]), "notes": notes, "ok": not air["trapped"], "v": h["v"]}
