"""Pintar color sobre la figura (numpy + OpenCV, sin Qt).

    k = ensure(model, pid)                       # la piel de la parte: tarda uno o dos segundos la primera vez
    st = Stroke(sculptor, brush, punto, normal, simetría); st.move(…); paso = st.end()
    fill(…), clear(…), colour_at(…)              # el bote, quitar lo pintado y el cuentagotas

El color va en una **textura** y no en los puntos: con triángulos de 0,6 mm (118.000 en una figura de 10 cm), una pincelada por puntos
sale con el borde mordido; en la textura, limpia, y RENDER, GLB, OBJ y 3MF la leen tal cual.

- `Skin.px` es lo pintado (r, g, b y cuánto tapa) y va aparte de lo de debajo —el dibujo o el color de la parte—, que no se toca: borrar
  lo devuelve. `Skin.page` es lo que se ve.
- Dentro de un trazo, la fuerza es cuánto tapa y no se acumula: pasar dos veces por el mismo sitio no lo carga más.
- El reparto (`uvc`) sale de `atlas.unfold`, o es el de la textura de la parte si ningún trozo pisa a otro. Esculpir no lo cambia; con
  otra malla, `carry` lleva lo pintado a su sitio.
"""
from __future__ import annotations

import math
import zlib

import cv2
import numpy as np

from . import atlas as A
from . import mesh as M
from .progress import beat, tick

SIDE = 3072                                  # lo más que mide la textura de una parte
PAGE = 2048                                  # la figura entera cabe, más o menos, en una de estas
FULL = 0.42                                  # lo que se aprovecha de ella
TILE = 64
LIKE = 20.0                                  # hasta qué diferencia de color (Lab) llega el bote


class Skin:
    def __init__(self, uvc: np.ndarray, w: int, h: int, px: np.ndarray | None = None):
        self.uvc, self.w, self.h = np.asarray(uvc, np.float32), w, h
        self.px = np.zeros((h, w, 4), np.uint8) if px is None else px
        self.rev = 0                                      # cambia cada vez que se pinta
        self.pending: list[tuple] = []                    # trozos de `page` por mandar a la tarjeta
        self.page = self.ground = None
        self._key = self._map = self._png = None

    def copy(self) -> "Skin":
        """Otra con lo pintado aparte (para guardarla mientras se sigue)."""
        k = Skin(self.uvc, self.w, self.h, self.px.copy())
        k.rev = self.rev
        return k

    @property
    def painted(self) -> bool:
        return bool(self.px[..., 3].any())

    # ------------------------------------------------------------------ qué px son de cada triángulo
    def map(self) -> tuple:
        """(desde dónde, px, baricéntricas, de qué px coge el color cada uno), con los px ordenados por triángulo."""
        if self._map is None:
            got = [(f.astype(np.int32), at.astype(np.int32), b[:, :2].astype(np.float32)) for f, at, b in A.pixels(self.uvc.astype(float) * [self.w, self.h], self.w)]
            f, at, b = (np.concatenate(x) for x in zip(*got)) if got else (np.zeros(0, np.int32), np.zeros(0, np.int32), np.zeros((0, 2), np.float32))
            start = np.concatenate([[0], np.cumsum(np.bincount(f, minlength=len(self.uvc)))])
            empty = np.ones(self.w * self.h, np.uint8)
            empty[at] = 0
            src = np.arange(self.w * self.h, dtype=np.int32)
            if len(at) and empty.any():                   # lo de fuera, con el color de al lado: sin costuras de cerca ni de lejos
                _d, near = cv2.distanceTransformWithLabels(empty.reshape(self.h, self.w), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
                of = np.zeros(int(near.max()) + 1, np.int32)
                near = near.reshape(-1)
                of[near[at]] = at
                src = of[near]
            self._map = start, at, b, src.reshape(self.h, self.w)
        return self._map

    def of(self, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(triángulo, px, baricéntricas) de los px de esos triángulos."""
        start, at, b, _src = self.map()
        n = start[faces + 1] - start[faces]
        i = np.repeat(start[faces] - np.concatenate([[0], np.cumsum(n)[:-1]]), n) + np.arange(int(n.sum())) if len(faces) else np.zeros(0, np.int64)
        b = b[i]
        return np.repeat(faces, n), at[i], np.column_stack([b, 1 - b.sum(axis=1)])

    # ------------------------------------------------------------------ lo que se ve
    def dress(self, model, pid: str) -> "Skin":
        """Pone al día lo de debajo (si ha cambiado el dibujo o el color de la parte) y lo que se ve."""
        from .doc import get
        m, p = model.mesh(pid), get(model.doc, pid)
        key = p["color"], p["back_paint"], model.paint(pid)[0], id(m.get("uvc"))
        if self.page is None or self._key != key:
            im, uv = A.picture(model, pid), model.uv(pid)
            _start, at, _b, _src = self.map()
            g = np.zeros((self.w * self.h, 3), np.uint8)
            for s in range(0, len(m["tri"]), 200_000):
                beat()
                f, at, b = self.of(np.arange(s, min(len(m["tri"]), s + 200_000)))
                g[at] = np.clip(np.round(A.under(p, m, uv, f, b, im)[:, ::-1] * 255), 0, 255)
            self.ground, self._key = g.reshape(self.h, self.w, 3), key
            self.page = np.zeros_like(self.ground)
            self.show(0, 0, self.w, self.h)
        return self

    def show(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Rehace un trozo de lo que se ve. Un poco más grande: los px de alrededor cogen el color de los de dentro."""
        self.rev += 1
        if self.page is None:
            return
        x0, y0, x1, y1 = max(0, x0 - 8), max(0, y0 - 8), min(self.w, x1 + 8), min(self.h, y1 + 8)
        src = self.map()[3][y0:y1, x0:x1]
        q, g = self.px.reshape(-1, 4)[src], self.ground.reshape(-1, 3)[src]
        a = q[..., 3:].astype(np.uint16)
        self.page[y0:y1, x0:x1] = (q[..., :3] * a + g * (255 - a) + 127) // 255
        self.pending.append((x0, y0, x1, y1))

    def png(self) -> bytes:
        if self._png is None or self._png[0] != (self.rev, self._key):
            self._png = (self.rev, self._key), cv2.imencode(".png", self.page[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 4])[1].tobytes()
        return self._png[1]

    # ------------------------------------------------------------------ cuadros, para deshacer
    def _cut(self, i: int) -> tuple:
        y, x = divmod(int(i), -(-self.w // TILE))
        return slice(y * TILE, min(self.h, (y + 1) * TILE)), slice(x * TILE, min(self.w, (x + 1) * TILE))

    def tiles(self, at: np.ndarray) -> np.ndarray:
        """Los cuadros en los que caen esos px."""
        wide = -(-self.w // TILE)
        got = np.zeros(wide * -(-self.h // TILE), bool)
        got[at // self.w // TILE * wide + at % self.w // TILE] = True
        return np.nonzero(got)[0]

    def put(self, tiles, data: list[bytes]) -> None:
        for i, d in zip(tiles, data):
            c = self._cut(i)
            self.px[c] = np.frombuffer(zlib.decompress(d), np.uint8).reshape(self.px[c].shape)
        self.redraw(tiles)

    def redraw(self, tiles) -> None:
        """Lo que se ve en esos cuadros; por filas, para no rehacer lo que hay en medio."""
        rows: dict[int, list] = {}
        for i in tiles:
            rows.setdefault(int(i) // -(-self.w // TILE), []).append(self._cut(i))
        for cs in rows.values():
            self.show(min(c[1].start for c in cs), cs[0][0].start, max(c[1].stop for c in cs), cs[0][0].stop)


# ------------------------------------------------------------------ hacerla y llevarla
def area(p: np.ndarray, t: np.ndarray) -> float:
    return float(np.linalg.norm(M.face_normals(p, t), axis=1).sum() / 2)


def density(total: float) -> float:
    """Px por mm para que una figura con esa superficie quepa en una textura."""
    return PAGE * math.sqrt(FULL / max(total, 1e-9))


def lay(p: np.ndarray, t: np.ndarray, k: float) -> tuple[np.ndarray, int, int]:
    """(uv de cada esquina, ancho, alto) de una malla desplegada a `k` px por mm, o los que quepan."""
    k = min(k, 0.7 * SIDE / math.sqrt(max(area(p, t), 1e-9)))
    while True:
        c, w, h = A.unfold(p, t, k)
        if max(w, h) <= SIDE:
            return c / [w, h], w, h
        k *= 0.95 * SIDE / max(w, h)


def _own(model, pid: str, m: dict, k: float) -> Skin | None:
    """El reparto de la textura que ya trae la parte, si vale para pintar: nada se pisa y no es más basta de lo que toca."""
    c = m.get("uvc")
    if c is None or c.min() < 0 or c.max() > 1 or (im := A.picture(model, pid)) is None or max(im.shape) > SIDE:
        return None
    h, w = im.shape[:2]
    c = c * [w, h]
    u, v = c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
    if np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2 < (0.7 * k) ** 2 * area(m["pos"], m["tri"]):
        return None
    hits, clash = np.zeros(w * h, np.uint8), 0
    for _f, at, b in A.pixels(c, w):
        at = at[b.min(axis=1) > 1e-3]
        clash += len(at) - len(np.unique(at)) + int(hits[at].sum())
        hits[at] = 1
    return Skin(m["uvc"], w, h) if clash < 0.001 * hits.sum() else None


def ensure(model, pid: str) -> Skin:
    """La piel de la parte, lista para pintar."""
    m = model.mesh(pid)
    if m.get("skin") is None:
        k = density(sum(area(model.mesh(p["id"])["pos"], model.mesh(p["id"])["tri"]) for p in model.doc["parts"]))
        got = _own(model, pid, m, k)
        if got is None:
            im, box = A.picture(model, pid), model.paint(pid)[1]
            if im is not None and m.get("uvc") is None:   # sin perder lo fino del dibujo
                k = max(k, im.shape[1] / (box[2] - box[0]))
            got = Skin(*lay(m["pos"], m["tri"], k))
        m["skin"] = got
    return m["skin"].dress(model, pid)


def seen(model, pid: str) -> Skin | None:
    """La piel con algo pintado, o None."""
    k = model.mesh(pid).get("skin")
    return k.dress(model, pid) if k is not None and k.painted else None


def carry(k: Skin | None, p, t, q, s) -> Skin | None:
    """Lo pintado en la malla (p, t), en la malla (q, s), que tiene la misma forma. None si no hay nada pintado."""
    if k is None or not k.painted:
        return None
    if t is s or np.array_equal(t, s):
        return k
    from .remesh import Surface
    c = k.uvc.astype(float) * [k.w, k.h]
    u, v = c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
    dens = math.sqrt(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2 / max(area(p, t), 1e-9))
    tick(0.05)
    out = Skin(*lay(q, s, dens))
    tick(0.35)
    old = M.edges(t)
    sf = Surface(p, t, max(float(np.linalg.norm(p[old[:, 0]] - p[old[:, 1]], axis=1).mean()), 1e-9) * 1.5)
    start, at, _b, src = k.map()                          # solo donde hay algo pintado, y lo que lo toca
    f = np.repeat(np.arange(len(t)), np.diff(start))
    near = np.zeros(len(p), bool)
    near[t[np.unique(f[k.px.reshape(-1, 4)[at, 3] > 0])]] = True
    tick(0.45)
    n = M.normals(q, s)
    where, bar, _d = sf.at(q, n)
    hot = near[t[where]].any(axis=1)
    for _ in range(3):
        grow = hot[s].any(axis=1)
        hot[s[grow]] = True
    faces = np.nonzero(hot[s].any(axis=1))[0]
    flat = np.concatenate([k.px[..., :3].astype(np.float32) * (k.px[..., 3:] / 255), k.px[..., 3:].astype(np.float32)], axis=2).reshape(-1, 4)[src]
    for a in range(0, len(faces), 20_000):
        tick(0.55 + 0.4 * a / max(len(faces), 1))
        f, to, b = out.of(faces[a:a + 20_000])
        x = np.einsum("ij,ijk->ik", b, q[s[f]])
        g, b, _d = sf.at(x, M.face_normals(q, s[f]) / np.maximum(np.linalg.norm(M.face_normals(q, s[f]), axis=1, keepdims=True), 1e-300), k=3)
        b = np.clip(b, 0, 1)
        uv = np.einsum("ij,ijk->ik", b / b.sum(axis=1, keepdims=True), c[g]) - 0.5
        got = A.sample(flat, *uv.T)
        alpha = got[:, 3:]
        out.px.reshape(-1, 4)[to] = np.clip(np.round(np.column_stack([got[:, :3] / np.maximum(alpha / 255, 1e-6), alpha])), 0, 255)
    return out


# ------------------------------------------------------------------ pintar
def _rgb(color: str) -> np.ndarray:
    return np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


class _Work:
    """Lo que va tapando un trazo, siempre desde cómo estaba al empezar."""

    def __init__(self, k: Skin):
        self.k, self.cov, self.was = k, np.zeros(k.w * k.h, np.float32), {}

    def add(self, at: np.ndarray, a: np.ndarray, color, off: bool) -> None:
        a = np.maximum(self.cov[at], a)
        on = a > self.cov[at]
        at, a = at[on], a[on]
        if not len(at):
            return
        tiles = self.k.tiles(at)
        for i in tiles:
            if i not in self.was:
                self.was[i] = self.k.px[self.k._cut(i)].copy()
        self.cov[at] = a
        old, a = self._old(at, tiles), a[:, None]
        px = self.k.px.reshape(-1, 4)
        if off:
            px[at, 3] = np.round(old[:, 3] * (1 - a[:, 0]))
        else:
            left = old[:, 3:] / 255 * (1 - a)
            top = a + left
            px[at] = np.round(np.column_stack([(color * a + old[:, :3] * left) / np.maximum(top, 1e-6), top * 255]))
        self.k.redraw(tiles)

    def _old(self, at: np.ndarray, tiles) -> np.ndarray:
        if not hasattr(self, "base"):
            self.base = np.empty((self.k.w * self.k.h, 4), np.uint8)          # sin tocar no ocupa: solo se llena por cuadros
            self.has = set()
        b = self.base.reshape(self.k.h, self.k.w, 4)
        for i in tiles:
            if i not in self.has:
                b[self.k._cut(i)] = self.was[i]
                self.has.add(i)
        return self.base[at].astype(np.float32)

    def step(self, name: str, pid: str) -> dict | None:
        """El paso del historial: los cuadros tocados, antes y después."""
        ids = [i for i, w in self.was.items() if not np.array_equal(w, self.k.px[self.k._cut(i)])]
        if not ids:
            return None
        before = [zlib.compress(self.was[i].tobytes(), 1) for i in ids]
        after = [zlib.compress(self.k.px[self.k._cut(i)].tobytes(), 1) for i in ids]
        return {"kind": "color", "name": name, "part": pid, "ids": np.array(ids), "before": before, "after": after,
                "bytes": 200 * len(ids) + sum(map(len, before)) + sum(map(len, after))}


class Stroke:
    """Un trazo de color, con lo mismo por fuera que los que esculpen (`brush.Stroke`)."""

    def __init__(self, s, brush, point, normal, symmetry: float | None):
        self.s, self.b, self.sym, self.done = s, brush, symmetry, False
        self.skin = ensure(s.model, s.pid)
        self.w = _Work(self.skin)
        e = M.edges(s.s.tri)
        self.reach = float(np.linalg.norm(s.pos[e[:, 0]] - s.pos[e[:, 1]], axis=1).max())
        self.last, self.normal = np.asarray(point, float).copy(), np.asarray(normal, float)
        self.dirty = self.dab(self.last, self.normal)

    def _dab(self, c, n) -> None:
        s, b = self.s, self.b
        ids, _d = s.near(np.asarray(c, np.float32), b.radius + self.reach)
        if not len(ids):
            return
        faces = np.unique(s.s.rings.tris(ids)[0])             # una arista estirada alarga `reach`: fuera lo que no llega a tocar el pincel
        q = s.pos[s.s.tri[faces]]
        mid = q.mean(axis=1)
        far = np.sqrt(((q - mid[:, None]) ** 2).sum(axis=2).max(axis=1))
        faces = faces[np.sqrt(((mid - c) ** 2).sum(axis=1)) < (b.radius + far) * 1.0001]
        f, at, bar = self.skin.of(faces)
        t = s.s.tri[f]
        d = np.linalg.norm(np.einsum("ij,ijk->ik", bar, s.pos[t]) - c, axis=1) / b.radius
        on = d < 1
        t, at, bar, d = t[on], at[on], bar[on], d[on]
        x = np.clip((1 - d) / max(b.edge, 1.5 / max(self.px(), 1.0)), 0, 1)
        a = x * x * (3 - 2 * x) * b.strength * (1 - np.einsum("ij,ij->i", bar, s.m["mask"][t]))
        if b.front:
            a = a * np.clip((np.einsum("ij,ijk->ik", bar, s.nrm[t]) @ n + 0.2) / 0.3, 0, 1)
        self.w.add(at, a, _rgb(b.color), b.invert)

    def px(self) -> float:
        """El radio del pincel en px de la textura: el borde nunca es más fino que uno y medio."""
        if not hasattr(self, "_dens"):
            c = self.skin.uvc * [self.skin.w, self.skin.h]
            u, v = c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]
            self._dens = math.sqrt(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / 2 / max(area(self.s.pos, self.s.s.tri), 1e-9))
        return self._dens * self.b.radius

    def dab(self, point, normal) -> np.ndarray:
        self._dab(point, normal)
        if self.sym is not None:
            self._dab(np.array([2 * self.sym - point[0], point[1], point[2]]), np.array([-normal[0], normal[1], normal[2]]))
        return np.zeros(0, np.int64)

    def move(self, point, normal=None) -> np.ndarray:
        p, n = np.asarray(point, float), self.normal if normal is None else np.asarray(normal, float)
        gap, way = 0.2 * self.b.radius, p - self.last
        length = float(np.linalg.norm(way))
        k = int(length / gap)
        for i in range(1, k + 1):
            q = self.normal * (1 - i * gap / length) + n * (i * gap / length)
            self.dab(self.last + way * (i * gap / length), q / max(float(np.linalg.norm(q)), 1e-12))
        if k:
            self.last, self.normal = self.last + way * (k * gap / length), n
        return np.zeros(0, np.int64)

    def end(self) -> dict | None:
        if self.done:
            return None
        self.done = True
        return self.w.step("Borrar lo pintado" if self.b.invert else "Pintar color", self.s.pid)


def fill(s, hit: dict, color: str, strength: float = 1.0, symmetry: float | None = None) -> dict | None:
    """El bote: la zona seguida de un color parecido al del sitio tocado (y la de su reflejo). Devuelve el paso del historial."""
    k, t = ensure(s.model, s.pid), s.s.tri
    page = cv2.cvtColor(k.page.astype(np.float32) / 255, cv2.COLOR_RGB2LAB).reshape(-1, 3)
    f, at, _b = k.of(np.arange(len(t)))
    n = np.maximum(np.bincount(f, minlength=len(t)), 1)[:, None]
    mean = np.column_stack([np.bincount(f, page[at, j], len(t)) for j in range(3)]) / n
    small = n[:, 0] <= 1
    if small.any():                                       # triángulos sin px suyos: el color del que tienen encima
        c = np.clip((k.uvc[small].mean(axis=1) * [k.w, k.h]).astype(int), 0, [k.w - 1, k.h - 1])
        mean[small] = page[k.map()[3][c[:, 1], c[:, 0]]]
    places, w = [(int(hit["tri"]), np.asarray(hit["point"], float))], _Work(k)
    if symmetry is not None:
        q = np.array([2 * symmetry - places[0][1][0], *places[0][1][1:]])
        ids, d = s.near(q.astype(np.float32), float(np.ptp(s.pos, axis=0).max()) * 0.05)
        if len(ids):
            places.append((int(s.s.rings.tris(ids[[d.argmin()]])[0][0]), q))
    pairs = A.pairs(t)
    for tri, _q in places:
        like = np.linalg.norm(mean - mean[tri], axis=1) < LIKE
        like[tri] = True
        q = pairs[like[pairs[:, 0]] & like[pairs[:, 1]]]
        lab = M.components(np.column_stack([q, q[:, 1]]), len(t))[1] if len(q) else np.arange(len(t))
        zone = like & (lab == lab[tri])
        rim = zone.copy()
        for _ in range(2):                                # el borde de la zona se decide px a px
            rim[pairs[rim[pairs[:, 1]], 0]] = True
            rim[pairs[rim[pairs[:, 0]], 1]] = True
        f, at, bar = k.of(np.nonzero(rim)[0])
        far = np.linalg.norm(page[at] - mean[tri], axis=1)
        a = np.where(zone[f] & (far < LIKE), 1.0, np.clip((1.5 * LIKE - far) / (0.5 * LIKE), 0, 1))
        w.add(at, (a * strength * (1 - np.einsum("ij,ij->i", bar, s.m["mask"][t[f]]))).astype(np.float32), _rgb(color), False)
    return w.step("Rellenar de color", s.pid)


def clear(model, pid: str) -> dict | None:
    """Quita todo lo pintado: vuelve a verse lo de debajo."""
    if model.mesh(pid).get("skin") is None:
        return None
    w = _Work(k := ensure(model, pid))
    at = np.nonzero(k.px[..., 3].reshape(-1))[0]
    w.add(at, np.ones(len(at), np.float32), None, True)
    return w.step("Quitar lo pintado", pid)


def rgb_at(model, pid: str, f: np.ndarray, bar: np.ndarray) -> np.ndarray:
    """El color que se ve (RGB 0..1) en esos sitios de esos triángulos."""
    k = seen(model, pid)
    if k is None:
        return A.base_at(model, pid, f, bar)
    uv = np.einsum("ij,ijk->ik", bar, k.uvc[f]) * [k.w, k.h] - 0.5
    return A.sample(k.page, *uv.T) / 255.0


def colour_at(model, pid: str, hit: dict) -> str:
    """El color que se ve en un punto de `Sculptor.pick`: para el cuentagotas."""
    m = model.mesh(pid)
    a, b, c = m["pos"][m["tri"][hit["tri"]]].astype(float)
    s, r = np.linalg.lstsq(np.column_stack([b - a, c - a]), np.asarray(hit["point"], float) - a, rcond=None)[0]
    bar = np.clip([1 - s - r, s, r], 0, 1)
    rgb = rgb_at(model, pid, np.array([hit["tri"]]), bar[None] / bar.sum())[0]
    return "#%02X%02X%02X" % tuple(np.clip(np.round(rgb * 255), 0, 255).astype(int))


def palette(model, pids=None, most: int = 8) -> list[str]:
    """Los colores que más se ven en la figura, sin casi iguales."""
    rows = []
    for p in model.doc["parts"]:
        if p["visible"] and (pids is None or p["id"] in pids):
            m = model.mesh(p["id"])
            f = np.random.default_rng(1).choice(len(m["tri"]), min(6000, len(m["tri"])), replace=False)
            w = np.linalg.norm(M.face_normals(m["pos"], m["tri"][f]), axis=1) * len(m["tri"]) / len(f)
            tips = np.stack([rgb_at(model, p["id"], f, np.tile(0.05 + 0.85 * np.eye(3)[k], (len(f), 1))) for k in range(3)])
            flat = np.ptp(tips, axis=0).max(axis=1) < 0.08                 # sin las mezclas de donde cambia el color
            rows.append(np.column_stack([tips.mean(axis=0), w])[flat])
    x = np.vstack(rows).astype(np.float32) if rows else np.zeros((0, 4), np.float32)
    if len(x) < 2:
        return []
    lab = cv2.cvtColor(x[None, :, :3], cv2.COLOR_RGB2LAB)[0]
    n = min(24, len(x))
    cv2.setRNGSeed(1)
    _e, of, mid = cv2.kmeans(lab, n, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5), 2, cv2.KMEANS_PP_CENTERS)
    size = np.bincount(of[:, 0], x[:, 3], n)
    got: list[int] = []
    for i in np.argsort(-size * (1 + np.hypot(mid[:, 1], mid[:, 2]) / 40)):   # lo vivo cuenta más: suele ser lo pequeño
        if size[i] > 0 and all(np.linalg.norm(mid[i] - mid[j]) > 14 for j in got):
            got.append(i)
    out = cv2.cvtColor(mid[None, got[:most]], cv2.COLOR_LAB2RGB)[0]
    return ["#%02X%02X%02X" % tuple(np.clip(np.round(c * 255), 0, 255).astype(int)) for c in out]
