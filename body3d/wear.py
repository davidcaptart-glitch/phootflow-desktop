"""El cuerpo listo para verse: malla fina, prenda base opaca y escena de `render3d` (numpy, sin Qt).

    m = model(figure({...}), {"elbow.L": 90})
    sc = scene(m)                              # piel, prenda y ojos, en mm

**Siempre lleva la prenda base**: pantalón corto y, en la mujer, también un top. La piel que tapa no va en la escena, así que no hay nada
debajo que enseñar. El color se puede cambiar; que sea opaca, no.

`model(…, bare=True)` es la única excepción (D-322): solo para TATTOO, con cuerpos adultos y porque quien lo usa apaga «Ropa interior».
La piel entera, lisa como un maniquí de escaparate, para colocar tatuajes en la cadera, la ingle, el glúteo o el bajo vientre.

`model(…, wear={"top": "bra", "bottom": "brief"})` es de TATTOO (D-532): otra ropa interior (`garments`), siempre opaca, también solo con cuerpos
adultos. Ahí la piel lleva la misma malla que entera, para que un tatuaje a medio tapar siga en su sitio; la que queda bajo la tela no se
pinta (`show`).

La malla fina tiene siempre los mismos triángulos en el mismo orden para un mismo sexo: `Surface.posed` de TATTOO sigue valiendo.
"""
from __future__ import annotations

import functools
import os

import numpy as np

from body3d import figure as F
from body3d import garments as G
from body3d import pose as P

SKIN, WEAR, EYES = "Piel", "Prenda base", "Ojos"
OFF = 2.5                                    # mm que la prenda se separa de la piel
UNDER = 30.0                                 # mm que la piel entra bajo la prenda
SINK = 5.0
COLOR = "#3A3F47"
BARE = "bare"                                # la piel entera: los mismos triángulos para mujer y hombre
CALM = 26.0                                  # mm alrededor de la punta del pecho que se dejan lisos
BURIED = 14.0                                # mm bajo una prenda elegida desde los que la piel ya no se pinta
PUBIS = (45.0, 40.0, -90.0, -60.0)           # lo mismo entre las piernas: medio ancho, de arriba abajo desde la cadera, y desde dónde hacia delante


class _Fine:
    """Una vuelta de Catmull–Clark sobre cuadriláteros, preparada para repetirla con otros puntos."""

    def __init__(self, q: np.ndarray, n: int):
        e = np.sort(np.stack([q, np.roll(q, -1, axis=1)], -1).reshape(-1, 2), axis=1)
        self.e, inv = np.unique(e, axis=0, return_inverse=True)
        self.fe = inv.reshape(-1, 4)
        self.q, self.n = q, n
        self.count = np.bincount(self.fe.reshape(-1), minlength=len(self.e))
        a, b, c, d = q.T
        ab, bc, cd, da = (self.fe + n).T
        m = np.arange(len(q)) + n + len(self.e)
        self.quads = np.stack([np.stack(x, 1) for x in ((a, ab, m, da), (b, bc, m, ab), (c, cd, m, bc), (d, da, m, cd))], 1).reshape(-1, 4)

    def _sum(self, i, x, n):
        return np.stack([np.bincount(i, x[:, k], n) for k in range(x.shape[1])], 1)

    def flat(self, v):
        """Sin suavizar (para las UV)."""
        return np.concatenate([v, v[self.e].mean(axis=1), v[self.q].mean(axis=1)])

    def smooth(self, v):
        f = v[self.q].mean(axis=1)
        mid = v[self.e].mean(axis=1)
        fs = self._sum(self.fe.reshape(-1), np.repeat(f, 4, axis=0), len(self.e))
        inner = (self.count == 2)[:, None]
        e = np.where(inner, (mid * 2 + fs) / 4, mid)
        n = np.bincount(self.q.reshape(-1), minlength=self.n)[:, None]
        k = np.maximum(n, 1)
        q = self._sum(self.q.reshape(-1), np.repeat(f, 4, axis=0), self.n) / k
        ne = np.bincount(self.e.reshape(-1), minlength=self.n)[:, None]
        r = self._sum(self.e.reshape(-1), np.repeat(mid, 2, axis=0), self.n) / np.maximum(ne, 1)
        p = (q + 2 * r + (k - 3) * v) / k
        edge = np.nonzero(self.count != 2)[0]
        if len(edge):                                                                       # el borde se suaviza solo con el borde
            on = np.bincount(self.e[edge].reshape(-1), minlength=self.n)[:, None]
            b = self._sum(self.e[edge].reshape(-1), np.repeat(mid[edge], 2, axis=0), self.n) / np.maximum(on, 1)
            p = np.where(on > 0, (v + b) / 2, p)
        return np.concatenate([np.where(n > 0, p, v), e, f])


def _halves(b: F.Base, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(arriba, abajo) de la prenda base en esos puntos."""
    y = p[:, 1]

    def at(bone, end="head"):
        return b.v[b.bones[bone][end], 1].mean()
    hip, knee, waist, breast = at("upperleg01.L"), at("lowerleg01.L"), at("spine04"), at("breast.L", "tail")
    return np.minimum(breast + 75 - y, y - breast + 85), np.minimum(waist - 0.02 * (waist - hip) - y, y - hip + 0.42 * (hip - knee))


def _zones(b: F.Base, sex: str) -> np.ndarray:
    """Cuánto entra cada punto en la prenda (mm; negativo, fuera), por su sitio en la malla de partida: vale para toda complexión y
    postura."""
    top, d = _halves(b, b.v)
    if sex == "female":
        d = np.maximum(d, top)
    return np.minimum(d, (0.5 - F.limb(b)) * 200)


def _cut(t: np.ndarray, d: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Recorta los triángulos por donde `d` pasa por cero: (triángulos, puntos, parte). El punto k está entre puntos[k, 0] y
    puntos[k, 1], a `parte[k]` del camino; así el borde sigue a la malla en cualquier postura."""
    pts, tri = {}, []

    def point(i, j=None):
        key = (i, i) if j is None else (min(i, j), max(i, j))
        return pts.setdefault(key, len(pts))
    for f in t:
        c = []
        for i, j in zip(f, np.roll(f, -1)):
            if d[i] > 0:
                c.append(point(i))
            if (d[i] > 0) != (d[j] > 0):
                c.append(point(i, j))
        tri += [[c[0], c[k], c[k + 1]] for k in range(1, len(c) - 1)]
    p = np.array(list(pts), np.int64)
    da, db = d[p[:, 0]], d[p[:, 1]]
    return np.array(tri, np.int64), p, np.where(p[:, 0] == p[:, 1], 0.0, da / np.where(da == db, 1, da - db))


def _cut_fast(t: np.ndarray, d: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lo mismo que `_cut`, mirando uno a uno solo los triángulos del borde."""
    n = (d[t] > 0).sum(axis=1)
    tri, p, w = _cut(t[(n > 0) & (n < 3)], d)
    ids, inv = np.unique(t[n == 3], return_inverse=True)
    pts, of = np.unique(np.concatenate([p, np.stack([ids, ids], 1)]), axis=0, return_inverse=True)
    of = of.reshape(-1)
    w2 = np.zeros(len(pts))
    w2[of[:len(p)]] = w
    return np.concatenate([of[tri], of[len(p) + inv.reshape(-1, 3)]]), pts, w2


class _Kit:
    """Lo que no cambia entre figuras del mismo sexo: triángulos, UV y qué es cada cosa."""

    def __init__(self, b: F.Base, sex: str, own: tuple = ()):
        d = _zones(b, sex) if sex != BARE else np.full(len(b.v), -1e3)
        g = _group(b, "helper-tights")
        self.calm = _calm(b) if sex == BARE or own else []
        self.hidden = (d[b.quads] > UNDER).all(axis=1) & (not own)
        if own:
            self._chosen(b, sex, own, g)
            return
        self.skin = b.quads[~self.hidden]
        self.fs, self.fc = _Fine(self.skin, len(b.v)), _Fine(g, len(b.v))
        self.pull = np.clip((d - 80) / 60, 0, 1)[:, None]                                    # la tela se tensa lejos de los bordes
        self.links = np.concatenate([self.fc.e, self.fc.e[:, ::-1]])
        self.sink = np.clip((self.fs.smooth(d[:, None]) - 3) / 6, 0, 1) * SINK              # lo que se mete la piel bajo la tela
        if sex != BARE:
            self._hug(b, d)
        uv = _Fine(b.uvq[~self.hidden], len(b.vt))
        pair, inv = np.unique(np.stack([self.fs.quads.reshape(-1), uv.quads.reshape(-1)], 1), axis=0, return_inverse=True)
        self.of, self.uv = pair[:, 0], uv.flat(b.vt)[pair[:, 1]]
        self.tri = F.tris(inv.reshape(-1, 4))
        if sex != BARE:
            self.wtri, self.wp, self.wt = _cut(F.tris(self.fc.quads), self.fc.smooth(d[:, None])[:, 0])
        self.eyes = _Eyes(b)

    def _chosen(self, b: F.Base, sex: str, own: tuple, g: np.ndarray) -> None:
        """Una prenda elegida. El corte se mide en la malla ya afinada, que un tirante es más estrecho que los cuadros de partida."""
        whole, wear, arm = _kit(b, BARE), dict(zip(("top", "bottom"), own)), F.limb(b)[:, None]

        def deep(p, a):
            return G.depth(sex, wear, p, a, lambda q: _halves(b, q))
        for k in ("skin", "fs", "of", "uv", "tri", "eyes"):
            setattr(self, k, getattr(whole, k))
        self.depth = deep(self.fs.smooth(b.v), self.fs.smooth(arm)[:, 0])
        self.sink = np.clip((self.depth[:, None] - 3) / 6, 0, 1) * SINK
        gone = (self.depth[self.of] > BURIED)[self.tri].all(axis=1)
        self.show = np.where(gone[:, None], self.tri[0, 0], self.tri)
        if own == (G.BASE, G.BASE):                                                          # la de siempre, tal cual: solo cambia de qué puntos de piel cuelga
            old = _kit(b, sex)
            for k in ("fc", "pull", "links", "hem", "hug", "tow", "wtri", "wp", "wt"):
                setattr(self, k, getattr(old, k))
            self.to = _same(old, self, len(b.v))[old.to]
            return
        once = _Fine(g, len(b.v))
        d = deep(once.smooth(b.v), once.smooth(arm)[:, 0])
        near = once.quads[(d[once.quads] > -30).any(axis=1)]
        self.twice = [once, _Fine(near, len(d))]
        self.fc = self.twice[1]
        rest = self.fc.smooth(once.smooth(b.v))
        d = deep(rest, self.fc.smooth(once.smooth(arm))[:, 0])
        self.links = np.concatenate([self.fc.e, self.fc.e[:, ::-1]])
        self.wtri, self.wp, self.wt = _cut_fast(F.tris(self.fc.quads), d)
        self._rest(rest, d, self.fs.smooth(b.v), np.unique(self.fs.quads), 34.0)

    def _hug(self, b: F.Base, d: np.ndarray) -> None:
        """Junto a los bordes, la tela se apoya en la piel: cada punto, sobre los puntos de piel que tiene más cerca en la malla de partida."""
        used = np.unique(self.fs.quads)
        self._rest(self.fc.smooth(b.v), self.fc.smooth(d[:, None])[:, 0], self.fs.smooth(b.v), used)

    def _rest(self, c, near, s, used, reach: float = 0.0) -> None:
        """`reach`: por franjas de altura, buscando solo a esos mm por encima y por debajo."""
        self.hem = np.nonzero((near > (-14 if reach else -25)) & (near < 45))[0]
        if reach:
            self.hem = self.hem[np.argsort(c[self.hem, 1], kind="stable")]
            used = used[np.argsort(s[used, 1], kind="stable")]
        full = used
        s = whole = s[used]
        i, w = [], []
        for x in np.array_split(c[self.hem], max(1, len(self.hem) // 400)):
            if reach:
                a, z = np.searchsorted(whole[:, 1], [x[0, 1] - reach, x[-1, 1] + reach])
                s, used = whole[a:z], full[a:z]
            q = np.sum(x * x, 1)[:, None] - 2 * x @ s.T + np.sum(s * s, 1)
            k = np.argpartition(q, 16, axis=1)[:, :16]
            z = 1 / (np.maximum(np.take_along_axis(q, k, 1), 0) + 60)
            i.append(used[k])
            w.append(z / z.sum(1, keepdims=True))
        self.to, self.tow = np.concatenate(i), np.concatenate(w)
        self.hug = np.clip((45 - near[self.hem]) / 30, 0, 1)[:, None]


def _same(old: _Kit, new: _Kit, n: int) -> np.ndarray:
    """Cada punto de la piel fina de `old`, qué punto es en la de `new` (que la tiene entera)."""
    a, z = old.fs.e @ [n, 1], new.fs.e @ [n, 1]                                              # las dos listas de lados, ordenadas
    return np.concatenate([np.arange(n), n + np.searchsorted(z, a), n + len(z) + np.nonzero(~old.hidden)[0]])


def _calm(b: F.Base) -> list:
    """Dónde la piel se deja lisa: [(puntos, de qué puntos salen, cuánto)]. Dentro de cada zona, la forma más suave que sigue a la piel de
    alrededor; vale para cualquier complexión y postura."""
    v, n = b.v[:b.nb], b.nb
    e = np.sort(np.stack([b.quads, np.roll(b.quads, -1, axis=1)], -1).reshape(-1, 2), axis=1)
    e = np.unique(e, axis=0)
    tip = v[b.bones["breast.L"]["tail"]].mean(axis=0)
    hip = v[:, 1] - b.v[b.bones["upperleg01.L"]["head"]].mean(axis=0)[1]
    zones = [np.linalg.norm(v - tip * [k, 1, 1], axis=1) < CALM for k in (1, -1)]
    zones.append((np.abs(v[:, 0]) < PUBIS[0]) & (hip < PUBIS[1]) & (hip > PUBIS[2]) & (v[:, 2] > PUBIS[3]))
    out = []
    for on in zones:
        near = on.copy()
        for _ in range(2):
            k = near[e].any(axis=1)
            near[e[k].reshape(-1)] = True
        ids = np.nonzero(near)[0]
        at = np.full(n, -1)
        at[ids] = np.arange(len(ids))
        x = at[e[near[e].all(axis=1)]]
        a = np.zeros((len(ids), len(ids)))
        a[x[:, 0], x[:, 1]] = a[x[:, 1], x[:, 0]] = 1
        lap = np.eye(len(ids)) - a / np.maximum(a.sum(1, keepdims=True), 1)
        inside = on[ids]
        full = np.isin(np.arange(len(ids)), np.concatenate([np.nonzero(inside)[0], np.nonzero(a[inside].any(axis=0))[0]]))
        lap = lap[full]
        m = -np.linalg.lstsq(lap[:, inside], lap[:, ~inside], rcond=None)[0]
        out.append((ids[inside], ids[~inside], m))
    return out


def _group(b: F.Base, name: str) -> np.ndarray:
    out, on = [], False
    with open(os.path.join(b.folder, "3dobjs", "base.obj"), encoding="utf-8") as f:
        for line in f:
            if line.startswith("g "):
                on = line.split()[1] == name
            elif on and line.startswith("f "):
                out.append([int(c.split("/")[0]) - 1 for c in line.split()[1:5]])
    return np.array(out, np.int64)


class _Eyes:
    """Los ojos, sujetos a tres puntos de la malla cada uno de los suyos."""

    def __init__(self, b: F.Base):
        d = os.path.join(b.folder, "eyes")
        self.scale, rows, on = {}, [], False
        with open(os.path.join(d, "high-poly", "high-poly.mhclo"), encoding="utf-8") as f:
            for line in f:
                t = line.split()
                if on and len(t) == 9:
                    rows.append(t)
                elif t and t[0].endswith("_scale"):
                    self.scale["xyz".index(t[0][0])] = (int(t[1]), int(t[2]), float(t[3]) * F.MM)
                elif t[:1] == ["verts"]:
                    on = True
        a = np.array(rows, float)
        self.i, self.w, self.d = a[:, :3].astype(np.int64), a[:, 3:6], a[:, 6:9] * F.MM
        vt, c = [], []
        with open(os.path.join(d, "high-poly", "high-poly.obj"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("vt "):
                    vt.append(line.split()[1:3])
                elif line.startswith("f "):
                    p = [x.split("/")[:2] for x in line.split()[1:]]
                    c += [[p[0], p[k], p[k + 1]] for k in range(1, len(p) - 1)]
        c = np.array(c, np.int64) - 1
        pair, inv = np.unique(c.reshape(-1, 2), axis=0, return_inverse=True)
        self.of, self.uv = pair[:, 0], (np.array(vt, float) * [1, -1] + [0, 1])[pair[:, 1]]
        self.tri = inv.reshape(-1, 3)
        with open(os.path.join(d, "materials", "brown_eye.png"), "rb") as f:
            self.png = f.read()

    def place(self, f: F.Figure, v: np.ndarray) -> np.ndarray:
        s = [abs(f.v[a, k] - f.v[b, k]) / r for k, (a, b, r) in sorted(self.scale.items())]
        out = np.einsum("nk,nkj->nj", self.w, f.v[self.i]) + self.d * s
        if v is f.v:
            return out
        for left in (True, False):                                                          # cada ojo gira entero con la cabeza
            on = (out[:, 0] > 0) == left
            k = np.unique(self.i[on])
            a, b = f.v[k], v[k]
            u, _s, wt = np.linalg.svd((a - a.mean(0)).T @ (b - b.mean(0)))
            r = (u @ np.diag([1, 1, np.sign(np.linalg.det(u @ wt))]) @ wt)
            out[on] = (out[on] - a.mean(0)) @ r + b.mean(0)
        return out


@functools.lru_cache(maxsize=8)
def _kit(b: F.Base, sex: str, own: tuple = ()) -> _Kit:
    return _Kit(b, sex, own)


def across(b: F.Base, tri: int, was: str, now: str) -> int | None:
    """El mismo trozo de piel en el otro cuerpo: el triángulo `tri` de la piel de `was` («male», «female» o `BARE`), contado en la de `now`. None si
    ahí lo tapa la prenda. Los puntos de la malla son los mismos; lo que cambia es qué piel queda a la vista."""
    k = np.nonzero(~_kit(b, was).hidden)[0][tri // 8]                                        # cada cuadrilátero da ocho triángulos, seguidos
    hidden = _kit(b, now).hidden
    return None if hidden[k] else int(np.count_nonzero(~hidden[:k])) * 8 + tri % 8


def normals(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    n = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    n = np.stack([sum(np.bincount(t[:, k], n[:, j], len(p)) for k in range(3)) for j in range(3)], 1)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def _tense(v: np.ndarray, k: _Kit) -> np.ndarray:
    """La prenda, tirante: no marca lo que hay debajo."""
    n = np.maximum(np.bincount(k.links[:, 0], minlength=len(v)), 1)
    for _ in range(12):
        m = np.stack([np.bincount(k.links[:, 0], v[k.links[:, 1], j], len(v)) for j in range(3)], 1) / n[:, None]
        v = v + (m - v) * k.pull * 0.6
    return v


def _mix(x: np.ndarray, k: _Kit) -> np.ndarray:
    return x[k.wp[:, 0]] * (1 - k.wt)[:, None] + x[k.wp[:, 1]] * k.wt[:, None]


def model(f: F.Figure, pose: dict | None = None, bare: bool = False, wear: dict | None = None) -> dict:
    """{"figure", "pose", "v" (la malla de partida movida), "skin", "wear", "eyes": {"pos", "nrm", "uv", "tri"},
    "covered": qué triángulos de la piel quedan bajo la prenda}. Con `bare` (solo TATTOO), la piel entera y lisa, y "wear" es None.
    `wear` (solo TATTOO): otra ropa interior; con ella, "depth" dice cuánto entra cada punto de la piel bajo la tela."""
    if bare or wear is not None:
        F.adult(f.spec)
        if f.spec.get("toon") and (bare or wear):                                       # un personaje de cómic, siempre vestido
            raise F.BodyError("Un personaje de cómic va siempre con su ropa base.")
    sex = f.spec["sex"]
    own = () if bare or wear is None else tuple(G.clean(sex, wear).values())
    k, v = _kit(f.base, BARE) if bare else _kit(f.base, sex, own), P.move(f, pose)
    body = v
    if k.calm:
        body = v.copy()
        for i, j, m in k.calm:
            body[i] = m @ v[j]
    s = k.fs.smooth(body)
    ns = normals(s, F.tris(k.fs.quads))
    cloth = None if bare else _dress(k, body, s, ns) if own else _dress(k, v, s)
    s = s - ns * k.sink
    e = k.eyes.place(f, v)
    ne = normals(e, k.eyes.of[k.eyes.tri])
    return {"figure": f, "pose": P.clean(pose), "v": v, "covered": (k.sink[k.of] > 0)[k.tri, 0].all(axis=1),
            "skin": {"pos": s[k.of], "nrm": ns[k.of], "uv": k.uv, "tri": k.tri, **({"show": k.show} if own else {})},
            **({"depth": k.depth[k.of]} if own else {}),
            "wear": cloth,
            "eyes": {"pos": e[k.eyes.of], "nrm": ne[k.eyes.of], "uv": k.eyes.uv, "tri": k.eyes.tri, "png": k.eyes.png}}


def _dress(k: _Kit, v: np.ndarray, s: np.ndarray, ns: np.ndarray | None = None) -> dict:
    c = k.fc.smooth(k.twice[0].smooth(v)) if hasattr(k, "twice") else k.fc.smooth(_tense(v, k))
    c[k.hem] += (np.einsum("nk,nkj->nj", k.tow, s[k.to]) - c[k.hem]) * k.hug
    n = normals(c, F.tris(k.fc.quads))
    out = c + n * OFF
    if ns is not None:                                                                       # doblado, el borde no se mete en la piel en que se apoya
        q, m = (np.einsum("nk,nkj->nj", k.tow, x[k.to]) for x in (s, ns))
        m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
        out[k.hem] += np.maximum(OFF * 0.6 - np.sum((out[k.hem] - q) * m, axis=1), 0)[:, None] * m
    return {"pos": _mix(out, k), "nrm": _mix(n, k), "uv": np.zeros((len(k.wp), 2)), "tri": k.wtri}


_EYES: dict = {}


def scene(m: dict, skin: dict | None = None, wear: str = COLOR) -> dict:
    """Una escena con tres objetos: piel, prenda base y ojos. `skin`: un material de `render3d.scene` (TATTOO pone el suyo)."""
    from render3d import scene as SC
    sc = SC.new_scene()
    mats = {"skin": SC.add_material(sc, skin or SC.material("matte", name=SKIN, color="#C99B80", roughness=0.55)),
            "wear": SC.add_material(sc, SC.material("fabric", name=WEAR, color=wear, opacity=1.0, alpha="opaque"))}
    t = SC.add_texture(sc, m["eyes"]["png"], name=EYES, wrap="clamp")
    sc["textures"][t] = _EYES.setdefault(id(m["eyes"]["png"]), sc["textures"][t])             # la misma ficha: el visor no la vuelve a leer en cada postura
    mats["eyes"] = SC.add_material(sc, SC.material("plastic", name=EYES, color="#FFFFFF", roughness=0.12, alpha="mask", maps={"base": t}))
    for k, name in (("skin", SKIN), ("wear", WEAR), ("eyes", EYES)):
        d = m[k]
        if d is None:
            continue
        SC.add_object(sc, SC.prim(d["pos"], d.get("show", d["tri"]), d["nrm"], d["uv"], mats[k]), name)
    return sc
