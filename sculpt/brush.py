"""Los pinceles sobre la malla de una parte: añadir y quitar volumen, alisar, aplanar, cortar, arrastrar y tapar (numpy, sin Qt).

    s = Sculptor(model, pid)
    hit = s.pick(ojo, direccion)                        # punto de la superficie bajo el ratón, o None
    st = s.stroke(Brush("inflate", radius=8), hit["point"], hit["normal"])
    st.move(punto, normal) …                            # toques repartidos a lo largo del trazo
    history.push(st.end())                              # un trazo = un paso; guarda solo los puntos tocados

- **Zona de trabajo.** La malla se reparte en bloques de puntos vecinos con su caja. Cada toque mira solo las cajas que
  tiene cerca, así que cuesta por lo que toca y no por lo grande que sea la malla.
- **Simetría**: el toque se repite reflejado en el eje; donde los dos se pisan no cuenta doble.
- **Máscara**: 0..1 por punto; 1 = no se mueve.
- `front`: solo lo que mira hacia donde se pinta, para que inflar el pecho no hunda la espalda en una parte fina. Arrastrar
  coge siempre todo lo que hay dentro del radio.
- **Dibujar** empuja todo el toque hacia el mismo lado, el de la zona (`inflate`, cada punto hacia el suyo). **Arcilla** pone una
  capa: rellena primero lo hundido y queda llana por arriba. **Aplanar** lleva la zona a su plano medio, que cambia con cada toque.
  **Recortar plano** fija el plano en el primer toque y solo quita lo que asoma: deja una cara plana, no baja más al insistir.
- **Pintar** no mueve nada: pone el color de `Brush.color` en los puntos (`col`: r, g, b y cuánto tapa), con la misma fuerza, caída,
  simetría y máscara; `invert` lo quita y vuelve a verse el dibujo. **Fundir** mezcla cada punto con sus vecinos. El detalle del color
  es el de la malla: para pintar algo fino hacen falta triángulos pequeños. `fill`, `unpaint` y `colour_at`, aparte del trazo.
- Un pincel solo mueve puntos: no añade triángulos. Estirar mucho una zona la deja con triángulos largos, y a mano sí se
  puede hacer que la malla se atraviese; `mesh.self_cuts` lo encuentra.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass

import numpy as np

from . import doc as D
from . import mesh as M

KINDS = {"clay": "Arcilla", "draw": "Dibujar", "inflate": "Inflar", "smooth": "Suavizar", "flatten": "Aplanar", "plane_cut": "Recortar plano",
          "grab": "Arrastrar", "pinch": "Pellizcar", "mask": "Máscara"}
COLOURS = {"paint": "Pintar", "blend": "Fundir colores"}         # los que cambian el color y no la forma
FALLOFFS = {"soft": "Suave", "linear": "Recta", "sharp": "En punta", "flat": "Plana"}
CUT = 0.06                       # cuánto entra «Recortar plano» por debajo de la zona, respecto al radio
SPACING = 0.12                   # un toque cada tanto radio
BLOCK = 128


@dataclass
class Brush:
    kind: str = "inflate"
    radius: float = 10.0             # mm
    strength: float = 0.5            # 0..1
    falloff: str = "soft"
    invert: bool = False             # hundir · abrir · borrar máscara
    front: bool = True
    color: str = "#C8C8C8"           # el que se pinta

    def __post_init__(self):
        self.rgb = _rgb(self.color)
        if self.kind not in {**KINDS, **COLOURS} or self.falloff not in FALLOFFS:
            raise ValueError("Ese pincel no existe")
        self.radius = max(float(self.radius), 1e-3)
        self.strength = min(1.0, max(0.0, float(self.strength)))


def _rgb(color: str) -> np.ndarray:
    if not (isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color)):
        raise ValueError("Ese color no existe")
    return np.array([int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def values(m: dict, kind: str) -> np.ndarray:
    """Lo que cambia un pincel o un paso del historial: el sitio, la máscara o el color de cada punto."""
    if kind == "mask":
        return m["mask"]
    if kind == "color" or kind in COLOURS:
        if m.get("col") is None:
            m["col"] = np.zeros((len(m["pos"]), 4), np.float32)
        return m["col"]
    return m["pos"]


def _over(old: np.ndarray, rgb: np.ndarray, a: np.ndarray) -> np.ndarray:
    """`rgb` encima de lo que hay, tapando `a` (0..1)."""
    a = a[:, None]
    left = old[:, 3:] * (1 - a)
    top = a + left
    return np.column_stack([(rgb * a + old[:, :3] * left) / np.maximum(top, 1e-9), top]).astype(np.float32)


def falloff(name: str, x: np.ndarray) -> np.ndarray:
    """1 en el centro, 0 en el borde (`x` = distancia entre radio)."""
    if name == "flat":
        return np.ones_like(x)
    if name == "linear":
        return 1 - x
    return (1 - x) ** 2 if name == "sharp" else (1 - x * x) ** 2


def _morton(p: np.ndarray) -> np.ndarray:
    """Un orden en el que lo cercano queda junto."""
    lo, size = p.min(axis=0), max(float(np.ptp(p, axis=0).max()), 1e-9)
    q = np.minimum((p - lo) / size * 1023, 1023).astype(np.int64)
    code = np.zeros(len(p), np.int64)
    for b in range(10):
        for k in range(3):
            code |= ((q[:, k] >> b) & 1) << (3 * b + k)
    return np.argsort(code, kind="stable")


class _Blocks:
    """Grupos de `BLOCK` cosas cercanas (puntos o triángulos) con su caja."""

    def __init__(self, center: np.ndarray, corners):
        n = len(center)
        order = _morton(center)
        self.pad = -n % BLOCK
        self.idx = np.concatenate([order, np.repeat(order[-1:], self.pad)]).reshape(-1, BLOCK)
        self.of = np.empty(n, np.int64)
        self.of[self.idx.reshape(-1)] = np.repeat(np.arange(len(self.idx)), BLOCK)
        self.corners = corners                            # índices → puntos (…, 3)
        self.lo, self.hi = np.empty((len(self.idx), 3), np.float32), np.empty((len(self.idx), 3), np.float32)
        self.dirty = np.ones(len(self.idx), bool)

    def fresh(self) -> None:
        k = np.nonzero(self.dirty)[0]
        if len(k):
            c = self.corners(self.idx[k]).reshape(len(k), -1, 3)
            self.lo[k], self.hi[k] = c.min(axis=1), c.max(axis=1)
            self.dirty[k] = False

    def take(self, hit: np.ndarray) -> np.ndarray:
        out = self.idx[hit].reshape(-1)
        return out[:-self.pad] if self.pad and hit[-1] else out


class _Shape:
    """Lo que no cambia mientras no cambien los triángulos: vecinos y bloques."""

    def __init__(self, m: dict):
        self.tri = m["tri"].astype(np.int32)
        self.rings = M.Rings(m["tri"], len(m["pos"]))
        self.rings.verts(np.zeros(0, np.int64))
        self.nrm = M.normals(m["pos"], m["tri"]).astype(np.float32)
        self.mark = np.zeros(len(m["pos"]), bool)
        p = m["pos"]
        self.points = _Blocks(p, lambda i: p[i])
        self.faces = _Blocks(p[self.tri].mean(axis=1), lambda i: p[self.tri[i]])


class Sculptor:
    """Una parte lista para esculpir. Mueve los puntos de `model.mesh(pid)` en su sitio."""

    def __init__(self, model: D.Model, pid: str):
        self.model, self.pid = model, pid
        self.m = model.mesh(pid)
        if self.m.get("shape") is None:
            self.m["shape"] = _Shape(self.m)
        self.pos, self.s = self.m["pos"], self.m["shape"]
        self.nrm = self.s.nrm

    # ------------------------------------------------------------------ dónde
    def near(self, c: np.ndarray, r: float) -> tuple[np.ndarray, np.ndarray]:
        """(puntos a menos de `r` de `c`, su distancia)."""
        b = self.s.points
        b.fresh()
        d = np.maximum(np.maximum(b.lo - c, c - b.hi), 0)
        ids = b.take(np.einsum("ij,ij->i", d, d) < r * r)
        d = self.pos[ids] - c
        d = np.einsum("ij,ij->i", d, d)
        ok = d < r * r
        return ids[ok], np.sqrt(d[ok])

    def pick(self, origin, direction) -> dict | None:
        """{"point", "normal", "tri", "dist"} de lo primero que toca el rayo."""
        from render3d.pick import ray_hit
        o, d = np.asarray(origin, float), np.asarray(direction, float)
        d = d / max(float(np.linalg.norm(d)), 1e-12)
        b = self.s.faces
        b.fresh()
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / np.where(np.abs(d) < 1e-12, 1e-12, d)
            a, c = (b.lo - 1e-3 - o) * inv, (b.hi + 1e-3 - o) * inv
        hit = np.minimum(a, c).max(axis=1) <= np.maximum(np.maximum(a, c).min(axis=1), 0)
        f = b.take(hit)
        h = ray_hit(self.pos.astype(float, copy=False), self.s.tri[f], o, d) if len(f) else None
        if h is None:
            return None
        t = self.s.tri[f[h[0]]]
        n = np.array([1 - h[1] - h[2], h[1], h[2]]) @ self.nrm[t]
        return {"point": o + d * h[3], "normal": n / max(float(np.linalg.norm(n)), 1e-12), "tri": int(f[h[0]]), "dist": h[3]}

    # ------------------------------------------------------------------ mover
    def moved(self, ids: np.ndarray) -> np.ndarray:
        """Pone al día normales y cajas alrededor de lo movido. Devuelve los puntos que hay que volver a mandar a la tarjeta."""
        s = self.s
        f, cnt, at = s.rings.tris(ids)
        s.points.dirty[s.points.of[ids]] = True
        s.faces.dirty[s.faces.of[f]] = True
        s.mark[s.tri[f]] = True                           # ellos y sus vecinos
        out = np.nonzero(s.mark)[0]
        s.mark[out] = False
        f, cnt, at = s.rings.tris(out)
        t = s.tri[f]
        n = M.face_normals(self.pos, t)
        n = np.add.reduceat(n, at, axis=0)
        self.nrm[out] = n / np.maximum(np.sqrt(np.einsum("ij,ij->i", n, n)), 1e-20)[:, None]
        return out

    def mean(self, ids: np.ndarray) -> np.ndarray:
        """El medio de los vecinos de cada punto."""
        v, cnt, at = self.s.rings.verts(ids)
        return np.add.reduceat(self.pos[v], at, axis=0) / cnt[:, None]

    def stroke(self, brush: Brush, point, normal=(0.0, 0.0, 1.0), symmetry: float | None = None) -> "Stroke":
        """Empieza un trazo. `symmetry` = la x del plano que refleja, o None."""
        return Stroke(self, brush, point, normal, symmetry)


class Stroke:
    def __init__(self, s: Sculptor, brush: Brush, point, normal, symmetry: float | None):
        self.s, self.b, self.sym = s, brush, symmetry
        self.last = np.asarray(point, np.float32).copy()
        self.normal = np.asarray(normal, np.float32)
        self.seen = np.zeros(len(s.pos), bool)
        self.ids: list[np.ndarray] = []
        self.before: list[np.ndarray] = []
        self.dirty = np.zeros(0, np.int64)                # lo que ha cambiado al empezar (el primer toque)
        self.dabs, self.done = 0, False
        self.cut = [self._plane(c, n) for c, n in self._sides(self.last, self.normal)] if brush.kind == "plane_cut" else []
        if brush.kind == "grab":
            self._hold = [self._weights(c, n) for c, n in self._sides(self.last, self.normal)]
            self._from = [s.pos[i].copy() for i, _w, _d in self._hold]
            self._start = self.last.copy()
        else:
            self.dirty = self.dab(self.last, self.normal)

    # ------------------------------------------------------------------ piezas
    def _flip(self, v, about: float) -> np.ndarray:
        return np.array([2 * about - v[0], v[1], v[2]], np.float32)

    def _sides(self, c, n) -> list:
        c, n = np.asarray(c, np.float32), np.asarray(n, np.float32)
        return [(c, n)] if self.sym is None else [(c, n), (self._flip(c, self.sym), self._flip(n, 0.0))]

    def _weights(self, c, n) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        ids, d = self.s.near(c, self.b.radius)
        w = falloff(self.b.falloff, d / self.b.radius)
        if self.b.kind != "mask":
            w = w * (1 - self.s.m["mask"][ids])
        if self.b.front and self.b.kind != "grab":
            w = w * np.clip((self.s.nrm[ids] @ n + 0.2) / 0.5, 0, 1)
        ok = w > 1e-5
        return ids[ok], w[ok].astype(np.float32), d[ok]

    def _flat(self, ids, w) -> tuple[np.ndarray, np.ndarray]:
        """(punto medio, normal) de la zona, contando más el centro del pincel."""
        n = w @ self.s.nrm[ids]
        return w @ self.s.pos[ids] / w.sum(), n / max(float(np.linalg.norm(n)), 1e-12)

    def _plane(self, c, n) -> tuple[np.ndarray, np.ndarray]:
        """El plano por el que se recorta en todo el trazo."""
        ids, w, _d = self._weights(c, n)
        if not len(ids):
            return c, n
        at, m = self._flat(ids, w)
        return at - m * (CUT * self.b.radius * (-1 if self.b.invert else 1)), m

    def _keep(self, ids: np.ndarray) -> None:
        new = ids[~self.seen[ids]]
        if len(new):
            self.seen[new] = True
            self.ids.append(new.astype(np.uint32))
            self.before.append(values(self.s.m, self.b.kind)[new].copy())

    def _merge(self, got: list) -> tuple[np.ndarray, np.ndarray]:
        """Los dos lados de la simetría en uno; donde se pisan, tanto como el que más."""
        if len(got) == 1:
            return got[0][0], got[0][2]
        ids = np.concatenate([g[0] for g in got])
        u, inv = np.unique(ids, return_inverse=True)
        w = np.concatenate([g[1] for g in got])
        total = np.bincount(inv, w, len(u))
        top = np.zeros(len(u))
        np.maximum.at(top, inv, w)
        d = np.concatenate([g[2] for g in got]).reshape(len(ids), -1)
        d = np.stack([np.bincount(inv, d[:, k], len(u)) for k in range(d.shape[1])], axis=1) * (top / np.maximum(total, 1e-20))[:, None]
        return u, d.astype(np.float32)

    # ------------------------------------------------------------------ un toque
    def dab(self, point, normal) -> np.ndarray:
        """Un toque del pincel. Devuelve los puntos que han cambiado (de sitio, de normal o de máscara)."""
        s, b, got = self.s, self.b, []
        sign = -1.0 if b.invert else 1.0
        for side, (c, n) in enumerate(self._sides(point, normal)):
            ids, w, _d = self._weights(c, n)
            if not len(ids):
                continue
            if b.kind == "inflate":
                move = s.nrm[ids] * (w * (sign * 0.06 * b.strength * b.radius))[:, None]
            elif b.kind == "draw":
                move = self._flat(ids, w)[1] * (w * (sign * 0.06 * b.strength * b.radius))[:, None]
            elif b.kind == "clay":
                at, m = self._flat(ids, w)
                lift = 0.06 * b.strength * b.radius
                h = sign * ((s.pos[ids] - at) @ m)
                move = m * (w * sign * np.clip(lift - h, 0, 2 * lift))[:, None]
            elif b.kind == "flatten":
                at, m = self._flat(ids, w)
                move = m * (w * (-sign * 0.5 * b.strength) * ((s.pos[ids] - at) @ m))[:, None]
            elif b.kind == "plane_cut":
                at, m = self.cut[side]
                h = (s.pos[ids] - at) @ m
                move = m * (-w * b.strength * (np.minimum(h, 0) if b.invert else np.maximum(h, 0)))[:, None]
            elif b.kind == "smooth":
                move = (s.mean(ids) - s.pos[ids]) * (w * b.strength)[:, None]
            elif b.kind == "pinch":
                to = c - s.pos[ids]
                move = (to - n * (to @ n)[:, None]) * (w * (sign * 0.12 * b.strength))[:, None]
            elif b.kind == "paint":
                move = w * b.strength ** 2
            elif b.kind == "blend":
                move = w * b.strength
            else:
                move = w * sign * 0.35 * b.strength
            got.append((ids, w, move))
        self.dabs += 1
        if not got:
            return np.zeros(0, np.int64)
        ids, move = self._merge(got)
        self._keep(ids)
        if b.kind == "mask":
            s.m["mask"][ids] = np.clip(s.m["mask"][ids] + move.reshape(-1), 0, 1)
            return ids
        if b.kind in COLOURS:
            col, a = values(s.m, b.kind), np.clip(move.reshape(-1), 0, 1)
            if b.kind == "blend":
                v, cnt, at = s.s.rings.verts(ids)
                near = np.concatenate([col[v][:, :3] * col[v][:, 3:], col[v][:, 3:]], axis=1)
                near = np.add.reduceat(near, at, axis=0) / cnt[:, None]
                old = np.concatenate([col[ids][:, :3] * col[ids][:, 3:], col[ids][:, 3:]], axis=1)
                new = old * (1 - a[:, None]) + near * a[:, None]
                col[ids] = np.concatenate([new[:, :3] / np.maximum(new[:, 3:], 1e-9), new[:, 3:]], axis=1)
            elif b.invert:
                col[ids, 3] *= 1 - a
            else:
                col[ids] = _over(col[ids], b.rgb, a)
            return ids
        s.pos[ids] += move
        return s.moved(ids)

    def move(self, point, normal=None) -> np.ndarray:
        """El ratón va a `point`. Devuelve los puntos que han cambiado."""
        p = np.asarray(point, np.float32)
        n = self.normal if normal is None else np.asarray(normal, np.float32)
        if self.b.kind == "grab":
            return self._grab(p - self._start)
        gap, out = SPACING * self.b.radius, []
        way = p - self.last
        length = float(np.linalg.norm(way))
        k = int(length / gap)
        for i in range(1, k + 1):
            t = i * gap / length
            q = self.normal * (1 - t) + n * t
            out.append(self.dab(self.last + way * t, q / max(float(np.linalg.norm(q)), 1e-12)))
        if k:
            self.last = self.last + way * (k * gap / length)
            self.normal = n
        return np.unique(np.concatenate(out)) if out else np.zeros(0, np.int64)

    def _grab(self, delta: np.ndarray) -> np.ndarray:
        """Lo cogido va con el ratón: siempre desde donde estaba al empezar, así que volver atrás lo deja igual."""
        got = [(i, w, w[:, None] * (delta if k == 0 else self._flip(delta, 0.0)))
               for k, (i, w, _d) in enumerate(self._hold) if len(i)]
        if not got:
            return np.zeros(0, np.int64)
        ids, move = self._merge(got)
        if not self.ids:
            self._keep(ids)
            self._base = self.s.pos[ids].copy()
        self.s.pos[ids] = self._base + move
        self.dabs += 1
        return self.s.moved(ids)

    def end(self) -> dict | None:
        """El paso del historial: solo los puntos tocados, antes y después. None si no se ha tocado nada."""
        if self.done or not self.ids:
            return None
        self.done = True
        ids = np.concatenate(self.ids)
        of = values(self.s.m, self.b.kind)
        before, after = np.concatenate(self.before), of[ids].copy()
        if np.array_equal(before, after):
            return None
        if self.b.kind in COLOURS:
            _recoloured(self.s.m)
        elif self.b.kind != "mask":
            self.s.model.touched(self.s.pid)
        kind = "mask" if self.b.kind == "mask" else "color" if self.b.kind in COLOURS else "points"
        return {"kind": kind, "name": {**KINDS, **COLOURS}[self.b.kind], "part": self.s.pid,
                "ids": ids, "before": before, "after": after, "bytes": ids.nbytes + before.nbytes + after.nbytes}


# ------------------------------------------------------------------ color sin trazo
def _recoloured(m: dict) -> None:
    m["col_rev"] = m.get("col_rev", 0) + 1


def _recolour(model: D.Model, pid: str, name: str, new) -> dict | None:
    m = model.mesh(pid)
    col = values(m, "color")
    after = np.asarray(new(col), np.float32)
    ids = np.nonzero((after != col).any(axis=1))[0]
    if not len(ids):
        return None
    step = {"kind": "color", "name": name, "part": pid, "ids": ids.astype(np.uint32), "before": col[ids].copy(), "after": after[ids]}
    col[ids] = after[ids]
    _recoloured(m)
    return {**step, "bytes": sum(step[k].nbytes for k in ("ids", "before", "after"))}


def fill(model: D.Model, pid: str, color: str) -> dict | None:
    """Toda la parte de un color, salvo lo tapado por la máscara. Devuelve el paso del historial."""
    return _recolour(model, pid, "Rellenar de color", lambda c: _over(c, _rgb(color), 1 - model.mesh(pid)["mask"]))


def unpaint(model: D.Model, pid: str) -> dict | None:
    """Quita lo pintado (menos lo tapado por la máscara): vuelve a verse el dibujo o el color de la parte."""
    return _recolour(model, pid, "Quitar la pintura", lambda c: np.column_stack([c[:, :3], c[:, 3] * model.mesh(pid)["mask"]]))


def colour_at(model: D.Model, pid: str, hit: dict) -> str:
    """El color que se ve en un punto de `Sculptor.pick`: para el cuentagotas."""
    from .atlas import base_at
    m = model.mesh(pid)
    t = m["tri"][hit["tri"]]
    a, b, c = m["pos"][t].astype(float)
    u, v, w = b - a, c - a, np.asarray(hit["point"], float) - a
    s, r = np.linalg.lstsq(np.column_stack([u, v]), w, rcond=None)[0]
    bar = np.clip([1 - s - r, s, r], 0, 1)
    bar = bar / bar.sum()
    rgb = base_at(model, pid, np.array([hit["tri"]]), bar[None])[0]
    if m.get("col") is not None:
        q = D.mix(m["col"][t], bar)
        rgb = rgb * (1 - q[3]) + q[:3] * q[3]
    return "#%02X%02X%02X" % tuple(np.clip(np.round(rgb * 255), 0, 255).astype(int))


class History:
    """Deshacer y rehacer. Un trazo guarda los puntos que tocó; un cambio de receta, las mallas de antes (sin copiarlas)."""

    def __init__(self, model: D.Model, max_bytes: int = 256 << 20):
        self.model, self.max = model, max_bytes
        self.done: list[dict] = []
        self.undone: list[dict] = []
        self.last: dict | None = None                     # el paso que se acaba de deshacer o rehacer

    def push(self, step: dict | None) -> None:
        if step is None:
            return
        self.done.append(step)
        self.undone.clear()
        total = sum(s["bytes"] for s in self.done)
        while total > self.max and len(self.done) > 1:
            total -= self.done.pop(0)["bytes"]

    def begin(self) -> tuple:
        """El estado de ahora, para `commit`: varios cambios seguidos (arrastrar un regulador) son un solo paso."""
        return self._state()

    def commit(self, name: str, before: tuple) -> None:
        after = self._state()
        if after[0] == before[0] and {k: id(m) for k, m in after[1].items()} == {k: id(m) for k, m in before[1].items()}:
            return
        old = {id(m) for m in after[1].values()}
        self.push({"kind": "doc", "name": name, "before": before, "after": after,
                   "bytes": 1024 + sum(m["pos"].nbytes * 2 + m["tri"].nbytes for m in before[1].values() if id(m) not in old)})

    def _state(self) -> tuple:
        parts = [{**{k: copy.deepcopy(v) for k, v in p.items() if k != "rings"}, "rings": p["rings"]} for p in self.model.doc["parts"]]
        return parts, dict(self.model._mesh)

    def change(self, pid: str, **kw) -> list[str]:
        """`Model.change` como un paso que se deshace."""
        return self.run("Cambiar la parte", lambda: self.model.change(pid, **kw))

    def run(self, name: str, fn):
        """Cualquier cambio del documento (quitar, ordenar, poner al día…) como un paso."""
        before = self._state()
        try:
            out = fn()
        except Exception:
            self._put(before)
            raise
        for p in self.model.doc["parts"]:
            self.model.mesh(p["id"])
        self.commit(name, before)
        return out

    def _put(self, state: tuple) -> None:
        self.model.doc["parts"][:] = [{**p, "recipe": dict(p["recipe"])} for p in state[0]]
        self.model._mesh = dict(state[1])

    def _apply(self, s: dict, side: str) -> None:
        if s["kind"] == "doc":
            self._put(s[side])
            return
        sc = Sculptor(self.model, s["part"])
        if s["kind"] in ("mask", "color"):
            values(sc.m, s["kind"])[s["ids"]] = s[side]
            if s["kind"] == "color":
                _recoloured(sc.m)
        else:
            sc.pos[s["ids"]] = s[side]
            sc.moved(s["ids"].astype(np.int64))
            self.model.touched(s["part"])

    def undo(self) -> str | None:
        """Deshace un paso y dice cuál; None si no queda ninguno."""
        if not self.done:
            return None
        s = self.done.pop()
        self._apply(s, "before")
        self.last = s
        self.undone.append(s)
        return s["name"]

    def redo(self) -> str | None:
        if not self.undone:
            return None
        s = self.undone.pop()
        self._apply(s, "after")
        self.last = s
        self.done.append(s)
        return s["name"]
