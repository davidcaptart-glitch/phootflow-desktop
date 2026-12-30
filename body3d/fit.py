"""De centímetros a cuerpo: la figura que da lo que mide la cinta, al momento (numpy, sin Qt).

    r = fit(spec, {"arm": 338, "waist": 792})        # mm. {"spec", "measures", "short"}
    r["spec"]                                        # la ficha de siempre: se guarda y se pinta como cualquiera
    r["short"]                                       # {"arm": (pedido, conseguido)}: hasta donde no llega, se dice; no se finge

Lo que se pide son las medidas de `Figure.measures`. Se mueven los reguladores de esas partes y, con tres contornos o más, también el peso y
el músculo de todo el cuerpo (`whole`): quien tiene la cintura, el brazo y el gemelo gruesos no los tiene sueltos en un cuerpo delgado. Entre
las soluciones que cuadran, la más cercana al cuerpo que ya había. Lo que no se pide se queda calculado, no medido.

**Es un parecido, no una medida**: cuadra donde se ha puesto la cinta; entre un sitio y otro, es la forma media de MakeHuman.

`_Fast` hace las mismas cuentas que `figure.figure` y `Figure.measures`, con las sumas ya preparadas y todos los cortes del torso a la vez;
`tests/test_body3d_fit.py` comprueba que dan lo mismo.
"""
from __future__ import annotations

import functools
import math

import numpy as np

from body3d import figure as F

GIRTHS = ("chest", "waist", "hips", "arm", "forearm", "wrist", "thigh", "calf")
LENGTHS = ("arm_length", "forearm_length", "thigh_length", "calf_length")
KEYS = GIRTHS + LENGTHS
NAMES = {"height": "Altura", "chest": "Pecho", "waist": "Cintura", "hips": "Cadera", "arm": "Brazo", "forearm": "Antebrazo", "wrist": "Muñeca",
         "thigh": "Muslo", "calf": "Gemelo", "arm_length": "Largo del brazo", "forearm_length": "Largo del antebrazo",
         "thigh_length": "Largo del muslo", "calf_length": "Largo de la pierna"}
ROUND = {"arm": ("upperarm01.L", "lowerarm01.L", 0.5), "forearm": ("lowerarm01.L", "wrist.L", 0.25), "wrist": ("lowerarm01.L", "wrist.L", 0.95),
         "thigh": ("upperleg01.L", "lowerleg01.L", 0.4), "calf": ("lowerleg01.L", "foot.L", 0.3)}
SPAN = {"arm_length": ("upperarm01.L", "lowerarm01.L"), "forearm_length": ("lowerarm01.L", "wrist.L"),
        "thigh_length": ("upperleg01.L", "lowerleg01.L"), "calf_length": ("lowerleg01.L", "foot.L")}
BAND = {"chest": (0.58, 0.80, np.argmax), "waist": (0.25, 0.55, np.argmin), "hips": (-0.01, 0.25, np.argmax)}
WHOLE_FROM = 3                               # contornos medidos para tocar también el peso y el músculo
MISS, DONE = 0.005, 0.0008                   # lo que se aparta de lo pedido para decir que no llega; y para darlo por bueno
ROOM, ENDS = 200.0, 0.03                      # mm de más por arriba y por abajo del torso; parte de la altura donde están plantas y coronilla
NEAR = 300.0                                 # mm de la malla de partida que se miran alrededor de cada corte (la cinta mira 130)
STEPS, SLOPES, KEEP = 12, 2, 0.02            # vueltas como mucho, y cuántas veces se miden las pendientes; cuánto tira el cuerpo que ya había
_MUSCLE, _WEIGHT = ("minmuscle", "averagemuscle", "maxmuscle"), ("minweight", "averageweight", "maxweight")


def _edges(t: np.ndarray) -> np.ndarray:
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0).T


class _Fast:
    """Un cuerpo con su sexo, proporciones, pecho y rasgos fijos: lo demás (altura, peso, músculo y partes) son sumas."""

    def __init__(self, b: F.Base, sex: str, proportions: float, bust: float, firm: float, features: tuple):
        self.base = b
        t = F.tris(b.quads)
        joints = {n for a in (*ROUND.values(), *SPAN.values()) for n in a[:2]} | {"clavicle.L"}
        mid = {n: b.v[b.bones[n]["head"]].mean(axis=0) for n in joints}
        c, y = b.v[t].mean(axis=1), b.v[:b.nb, 1]
        low, neck, tall = mid["upperleg01.L"][1], mid["clavicle.L"][1], float(np.ptp(y))
        trunk = _edges(t[(F.limb(b)[t] <= 0.5).all(axis=1) & (c[:, 1] > low - ROOM) & (c[:, 1] < neck + ROOM)])
        near = {}
        for k, (a, z, q) in ROUND.items():                                                   # solo lo que queda cerca de cada corte
            near[k] = _edges(t[np.linalg.norm(c - (mid[a] * (1 - q) + mid[z] * q), axis=1) < NEAR])
        ends = np.nonzero((y < y.min() + ENDS * tall) | (y > y.max() - ENDS * tall))[0]      # plantas y coronilla: la altura
        own = np.unique(np.concatenate([ends, trunk.ravel(), *(e.ravel() for e in near.values()), *(b.bones[n]["head"] for n in joints)]))
        where = np.full(len(b.v), -1)
        where[own] = np.arange(len(own))
        self.own, self.where, self.joints = own, where, {n: where[b.bones[n]["head"]] for n in joints}
        self.trunk, self.near, self.ends = where[trunk], {k: where[e] for k, e in near.items()}, where[ends]
        f, v = b.folder, b.v.copy()
        for name, k in zip(("african", "asian", "caucasian"), features):
            F._add(v, f, f"macrodetails/{name}-{sex}-young", k)
        self.start = v[own]
        p = 2 * proportions - 1
        self.mix, self.low, self.tall = (np.zeros((3, 3, len(own), 3)) for _ in range(3))
        for i, m in enumerate(_MUSCLE):
            for j, w in enumerate(_WEIGHT):
                n, d = f"{m}-{w}", np.zeros_like(v)
                F._add(d, f, f"macrodetails/universal-{sex}-young-{n}", 1.0)
                F._add(d, f, f"macrodetails/proportions/{sex}-young-{n}-{'ideal' if p > 0 else 'uncommon'}proportions", abs(p))
                if sex == "female":
                    for c, kc in F._three(bust, ("mincup", "averagecup", "maxcup")):
                        for r, kr in F._three(firm, ("minfirmness", "averagefirmness", "maxfirmness")):
                            if (c, r) != ("averagecup", "averagefirmness"):
                                F._add(d, f, f"breast/female-young-{n}-{c}-{r}", kc * kr)
                self.mix[i, j] = d[own]
                for out, how in ((self.low, "min"), (self.tall, "max")):
                    d = np.zeros_like(v)
                    F._add(d, f, f"macrodetails/height/{sex}-young-{n}-{how}height", 1.0)
                    out[i, j] = d[own]
        self.parts = {}

    def _part(self, k: str, up: bool):
        if (k, up) not in self.parts:
            i, d = zip(*(F.target(self.base.folder, f"{t}-{'incr' if up else 'decr'}") for t in F.SLIDERS[k][1]))
            i, d = self.where[np.concatenate(i)], np.concatenate(d)
            self.parts[k, up] = i[i >= 0], d[i >= 0]
        return self.parts[k, up]

    def points(self, height: float, weight: float, muscle: float, shape: dict) -> np.ndarray:
        v, low, tall = self.start.copy(), 0.0, 0.0
        for m, km in F._three(muscle, range(3)):
            for w, kw in F._three(weight, range(3)):
                v += self.mix[m, w] * (km * kw)
                low, tall = low + self.low[m, w] * (km * kw), tall + self.tall[m, w] * (km * kw)
        for k, x in shape.items():
            if x:
                i, d = self._part(k, x > 0)
                np.add.at(v, i, d * abs(x)) if len(F.SLIDERS[k][1]) > 1 else v.__setitem__(i, v[i] + d * abs(x))
        y, lo, hi = v[self.ends, 1], low[self.ends, 1], tall[self.ends, 1]                    # como `figure._to_height`
        a, z = -1.0, 1.0
        for _ in range(40):
            x = (a + z) / 2
            a, z = (x, z) if np.ptp(y + (hi * x if x > 0 else lo * -x)) < height else (a, x)
        x = (a + z) / 2
        v += tall * x if x > 0 else low * -x
        return v * (height / float(np.ptp(v[self.ends, 1])))

    def _joint(self, v, n):
        return v[self.joints[n]].mean(axis=0)

    def measure(self, v: np.ndarray, keys=KEYS, at: dict | None = None) -> dict:
        """`at`: a qué altura del torso se tomaron las medidas (sale lleno). Si ya viene, solo se cortan esas: es lo que cuesta."""
        out = {}
        if any(k in BAND for k in keys):
            crotch, neck = self._joint(v, "upperleg01.L")[1], self._joint(v, "clavicle.L")[1]
            mine, r = [k for k in keys if k in BAND], np.linspace(0, 1, 90)
            if at:
                rows = sorted({at[k] for k in mine})
                c = dict(zip(rows, _belt(v, self.trunk, crotch + (neck - crotch) * r[rows])))
                out.update((k, float(c[at[k]])) for k in mine)
            else:
                hs = np.linspace(crotch, neck, 90)
                r = (hs - crotch) / (neck - crotch)
                ok = np.nonzero(r <= max(BAND[k][1] for k in mine))[0]
                c = np.concatenate([_belt(v, self.trunk, hs[ok]), np.zeros(90 - len(ok))])
                for k in mine:
                    a, z, how = BAND[k]
                    i = np.nonzero((r >= a) & (r <= z))[0]
                    i = int(i[how(c[i])])
                    out[k] = float(c[i])
                    if at is not None:
                        at[k] = i
        for k in keys:
            if k in ROUND:
                a, z = (self._joint(v, n) for n in ROUND[k][:2])
                n = (z - a) / np.linalg.norm(z - a)
                out[k] = _cut(v, self.near[k], a + (z - a) * ROUND[k][2], n)
            elif k in SPAN:
                a, z = (self._joint(v, n) for n in SPAN[k])
                out[k] = float(np.linalg.norm(z - a))
        return out


def _hull(q: np.ndarray) -> float:
    import cv2
    return float(cv2.arcLength(cv2.convexHull(q.astype(np.float32)), True)) if len(q) > 2 else 0.0


def _belt(v: np.ndarray, e: np.ndarray, hs: np.ndarray) -> np.ndarray:
    """La cinta a todas esas alturas de una vez: cada arista, solo en los cortes que cruza."""
    p, q = v[e[0]], v[e[1]]
    lo, hi = np.minimum(p[:, 1], q[:, 1]), np.maximum(p[:, 1], q[:, 1])
    i, j = np.searchsorted(hs, lo, "right"), np.searchsorted(hs, hi, "right")
    n = j - i
    k = np.repeat(np.arange(len(n)), n)
    s = np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n) + i[k]
    f = ((hs[s] - p[k, 1]) / (q[k, 1] - p[k, 1]))[:, None]
    x = (p[k] + (q[k] - p[k]) * f)[:, [0, 2]]
    order = np.argsort(s, kind="stable")
    return np.array([_hull(g) for g in np.split(x[order], np.searchsorted(s[order], np.arange(1, len(hs))))])


def _cut(v: np.ndarray, e: np.ndarray, p: np.ndarray, n: np.ndarray, reach: float = 130) -> float:
    q = _ring(v, e, p, n, reach)
    a = np.cross(n, [0.0, 0, 1] if abs(n[2]) < 0.9 else [1.0, 0, 0])
    a /= np.linalg.norm(a)
    return _hull(np.column_stack([q @ a, q @ np.cross(n, a)]))


def _ring(v, e, p, n, reach) -> np.ndarray:
    d = (v - p) @ n
    a, b = e
    k = (d[a] < 0) != (d[b] < 0)
    a, b = a[k], b[k]
    q = v[a] + (v[b] - v[a]) * (d[a] / (d[a] - d[b]))[:, None] - p
    return q[np.linalg.norm(q, axis=1) < reach]


@functools.lru_cache(maxsize=2)
def _fast(folder: str | None, sex: str, *rest) -> _Fast:
    return _Fast(F.base(folder), sex, *rest)


def _of(spec: dict, folder: str | None) -> _Fast:
    return _fast(folder, spec["sex"], spec["proportions"], spec["bust"], spec["firm"], tuple(spec["features"]))


def warm(spec: dict, folder: str | None = None) -> None:
    """Lo que se prepara una vez por cuerpo (décimas de segundo): para hacerlo en un hilo al abrir «Ajustar el cuerpo»."""
    f = _of(F.clean(spec), folder)
    for k in KEYS:
        f._part(k, True), f._part(k, False)


def measures(spec: dict, folder: str | None = None) -> dict:
    """Lo mismo que `figure(spec).measures()`, unas cincuenta veces más rápido."""
    s = F.clean(spec)
    f = _of(s, folder)
    return {"height": s["height_mm"], **f.measure(f.points(s["height_mm"], s["weight"], s["muscle"], s["shape"]))}


def levels(spec: dict, folder: str | None = None) -> dict:
    """{contorno del torso: a qué altura se pone la cinta, de 0 (la ingle) a 1 (la clavícula)}."""
    s, at = F.clean(spec), {}
    f = _of(s, folder)
    f.measure(f.points(s["height_mm"], s["weight"], s["muscle"], s["shape"]), tuple(BAND), at)
    return {k: at[k] / 89 for k in BAND}


def _asked(want: dict) -> dict:
    out = {}
    for k, v in want.items():
        if k not in NAMES:
            raise F.BodyError("Esa medida no se conoce.")
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = math.nan
        if not (math.isfinite(v) and v > 0):
            raise F.BodyError(f"{NAMES[k]}: escribe una medida en centímetros.")
        out[k] = v
    return out


def fit(spec: dict, want: dict, whole: bool | None = None, folder: str | None = None) -> dict:
    """El cuerpo más parecido a `spec` que mide lo que dice `want` (mm). `whole`: si el peso y el músculo de todo el cuerpo pueden cambiar;
    sin decirlo, con `WHOLE_FROM` contornos o más. La altura, exacta; una que no es de adulto se rechaza."""
    want = _asked(want)
    s = F.clean(spec)
    if s.get("toon"):
        raise F.BodyError("Un personaje de cómic no se ajusta con la cinta.")
    if "height" in want:
        s = F.clean({**s, "height_mm": want.pop("height")})
    f, keys = _of(s, folder), [k for k in KEYS if k in want]
    if whole is None:
        whole = sum(k in GIRTHS for k in keys) >= WHOLE_FROM
    names = keys + (["weight", "muscle"] if whole else [])
    lo = np.array([-1.0] * len(keys) + [0.0] * (len(names) - len(keys)))
    x0 = np.array([s["shape"].get(k, 0.0) for k in keys] + [s[k] for k in names[len(keys):]])
    goal = np.array([want[k] for k in keys])
    tug = np.array([KEEP] * len(keys) + [KEEP / 2] * (len(names) - len(keys)))              # el conjunto se mueve antes que una parte suelta

    def put(x):
        d = dict(zip(names, x))
        return {**s, "weight": float(d.pop("weight", s["weight"])), "muscle": float(d.pop("muscle", s["muscle"])),
                "shape": {**s["shape"], **{k: float(v) for k, v in d.items()}}}

    def look(x, at=None):
        d = put(x)
        m = f.measure(f.points(d["height_mm"], d["weight"], d["muscle"], d["shape"]), keys, at)
        return np.array([m[k] for k in keys]) / goal - 1                                    # en partes de lo pedido

    x, best = x0, None
    if keys:
        at = {}
        r = look(x, at)
        jac, fresh, slopes = None, False, 0
        best = (np.abs(r).max(), x)
        for _ in range(STEPS):
            if np.abs(r).max() < DONE:
                break
            if jac is None:
                if slopes == SLOPES:                                                         # no llega: seguir no lo arregla
                    break
                slopes += 1
                jac, fresh = np.zeros((len(keys), len(names))), True
                for j in range(len(names)):
                    up = r[j] < 0 if j < len(keys) else x[j] < 0.5                         # hacia donde va a ir: crecer y menguar no son la misma forma
                    toward = 0.08 if (up and x[j] < 0.9) or x[j] < lo[j] + 0.1 else -0.08
                    y = x.copy()
                    y[j] += toward
                    jac[:, j] = (look(y, at) - r) / toward
            step = _step(jac, r, x, lo, tug)
            y = np.clip(x + step, lo, 1.0)
            if np.abs(y - x).max() < 1e-5:
                break
            now = {}
            new = look(y, now)
            if np.abs(new).max() > 0.7 * np.abs(r).max() and not fresh:                      # la pendiente de antes ya no vale: se mide otra vez
                jac = None
            elif jac is not None:                                                            # si vale, se corrige con lo que acaba de pasar
                h = y - x
                jac, fresh = jac + np.outer(new - r - jac @ h, h) / (h @ h), False
            x, r, at = y, new, now
            if np.abs(r).max() < best[0]:
                best = (np.abs(r).max(), x)
        x = best[1]
    out = F.clean(put(x))
    got = measures(out, folder)
    return {"spec": out, "measures": got, "short": {k: (want[k], got[k]) for k in keys if abs(got[k] / want[k] - 1) > MISS}}


def _step(jac, r, x, lo, tug) -> np.ndarray:
    """El paso más corto que cuadra las medidas sin salirse: lo que llega al tope se queda en él y se rehace lo demás."""
    step, free = np.zeros_like(x), np.ones(len(x), bool)
    for _ in range(len(x)):
        a = np.vstack([jac[:, free], np.diag(tug[free]) * 0.05])
        b = np.concatenate([-(r + jac[:, ~free] @ step[~free]), np.zeros(free.sum())])
        d = np.linalg.lstsq(a, b, rcond=None)[0]
        y = x[free] + d
        out = (y < lo[free] - 1e-9) | (y > 1 + 1e-9)
        step[free] = np.clip(y, lo[free], 1) - x[free]
        if not out.any():
            break
        i = np.nonzero(free)[0]
        free[i[out]] = False
        if not free.any():
            break
    return step


def reach(spec: dict, key: str, folder: str | None = None) -> tuple[float, float]:
    """Entre qué medidas se puede mover esa parte, sin tocar el resto: los topes de un tirador."""
    s = F.clean(spec)
    return tuple(measures({**s, "shape": {**s["shape"], key: v}}, folder)[key] for v in (-1.0, 1.0))


def text(short: dict) -> str:
    """Lo que no llega, dicho para el usuario."""
    def cm(v):
        return f"{v / 10:.1f}".replace(".", ",")
    return " ".join(f"{NAMES[k]}: pides {cm(a)} cm y este cuerpo llega a {cm(b)}." for k, (a, b) in short.items())
