"""La forma del cuerpo: hombre o mujer, altura en mm, complexión, músculo y proporciones (numpy, sin Qt).

    f = figure({"sex": "female", "height_mm": 1680, "weight": 0.6})    # en mm, de pie, con los pies en y = 0 y mirando a +Z
    f.measures()                                                       # altura, contornos y largos, medidas sobre la malla

La malla es siempre la misma: solo se mueven sus puntos. Por eso un tatuaje o una prenda colocados en ella siguen en su sitio al cambiar
la complexión o la postura.

`weight`, `muscle` y `proportions` van de 0 a 1, con el cuerpo medio en 0.5. `shape` afina una parte, de −1 a 1 (`SLIDERS`). La
izquierda y la derecha son las de la persona: su izquierda es +X. `toon`: las proporciones de un personaje de cómic (`body3d.toon`).

**Solo personas adultas.** Las formas de niño no están entre los archivos y las alturas que no son de adulto no se aceptan.
"""
from __future__ import annotations

import copy
import functools
import json
import math
import os

import numpy as np

from body3d import source

MM = 100.0                                   # la malla de MakeHuman va en decímetros
SEX = {"female": "Mujer", "male": "Hombre"}
HEIGHT = {"female": 1660.0, "male": 1770.0}  # de partida
HEIGHTS = (1400.0, 2150.0)                   # lo que se acepta: adultos
SPEC = {"v": 1, "sex": "female", "height_mm": None, "weight": 0.5, "muscle": 0.5, "proportions": 0.5, "bust": 0.5, "firm": 0.5,
        "features": [1 / 3, 1 / 3, 1 / 3], "shape": {}}
# regulador: (nombre, formas que lo mueven, sin su −decr / −incr)
SLIDERS = {
    "shoulders": ("Ancho de hombros", ["measure/measure-shoulder-dist"]),
    "chest": ("Contorno de pecho", ["measure/measure-bust-circ"]),
    "waist": ("Contorno de cintura", ["measure/measure-waist-circ"]),
    "hips": ("Contorno de cadera", ["measure/measure-hips-circ"]),
    "belly": ("Barriga", ["stomach/stomach-tone"]),
    "buttocks": ("Glúteos", ["buttocks/buttocks-volume"]),
    "neck": ("Contorno de cuello", ["measure/measure-neck-circ"]),
    "arm": ("Grosor del brazo", ["measure/measure-upperarm-circ"]),
    "forearm": ("Músculo del antebrazo", ["armslegs/l-lowerarm-muscle", "armslegs/r-lowerarm-muscle"]),
    "wrist": ("Grosor de la muñeca", ["measure/measure-wrist-circ"]),
    "thigh": ("Grosor del muslo", ["measure/measure-thigh-circ"]),
    "calf": ("Grosor del gemelo", ["measure/measure-calf-circ"]),
    "arm_length": ("Largo del brazo", ["measure/measure-upperarm-length"]),
    "forearm_length": ("Largo del antebrazo", ["measure/measure-lowerarm-length"]),
    "thigh_length": ("Largo del muslo", ["measure/measure-upperleg-height"]),
    "calf_length": ("Largo de la pierna", ["measure/measure-lowerleg-height"]),
}


class BodyError(ValueError):
    """El texto lo dice para el usuario."""


def _num(v, default: float, lo: float, hi: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(max(v, lo), hi) if math.isfinite(v) else default


def clean(spec: dict | None = None) -> dict:
    """La ficha completa y dentro de sus límites; lo que no conoce se conserva. Una altura que no es de adulto no se arregla: se rechaza."""
    s = {**copy.deepcopy(SPEC), **copy.deepcopy(spec or {})}
    s["sex"] = s["sex"] if s["sex"] in SEX else "female"
    h = s["height_mm"]
    h = HEIGHT[s["sex"]] if h is None else _num(h, math.nan, -1e9, 1e9)
    if not HEIGHTS[0] <= h <= HEIGHTS[1]:
        raise BodyError(f"El cuerpo es de una persona adulta: la altura va de {HEIGHTS[0] / 10:.0f} a {HEIGHTS[1] / 10:.0f} cm.")
    s["height_mm"] = h
    for k in ("weight", "muscle", "proportions", "bust", "firm"):
        s[k] = _num(s[k], 0.5, 0.0, 1.0)
    f = s["features"] if isinstance(s["features"], (list, tuple)) and len(s["features"]) == 3 else SPEC["features"]
    f = [_num(v, 0.0, 0.0, 1.0) for v in f]
    s["features"] = [v / sum(f) for v in f] if sum(f) > 0 else list(SPEC["features"])
    s["shape"] = {k: _num(v, 0.0, -1.0, 1.0) for k, v in (s["shape"] if isinstance(s["shape"], dict) else {}).items() if k in SLIDERS}
    if "toon" in s:
        from body3d import toon
        s["toon"] = toon.clean(s["toon"])
        if not s["toon"]:
            del s["toon"]
    return s


# ------------------------------------------------------------------ los datos
class Base:
    """La malla de partida y su esqueleto, tal como vienen."""

    def __init__(self, folder: str):
        self.folder = folder
        v, vt, groups, g = [], [], {}, None
        with open(os.path.join(folder, "3dobjs", "base.obj"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("v "):
                    v.append(line.split()[1:4])
                elif line.startswith("vt "):
                    vt.append(line.split()[1:3])
                elif line.startswith("g "):
                    g = groups.setdefault(line.split()[1], [])
                elif line.startswith("f "):
                    g.append([c.split("/")[:2] for c in line.split()[1:5]])
        self.v = np.array(v, float) * MM
        self.vt = np.array(vt, float) * [1, -1] + [0, 1]                                     # (0, 0) arriba, como glTF
        q = np.array(groups["body"], np.int64) - 1
        self.quads, self.uvq = q[..., 0], q[..., 1]
        self.nb = int(self.quads.max()) + 1                                                  # los del cuerpo van los primeros
        with open(os.path.join(folder, "rigs", "default.mhskel"), encoding="utf-8") as f:
            sk = json.load(f)
        self.bones = {}
        left = dict(sk["bones"])
        while left:                                                                          # los padres, antes que los hijos
            now = [b for b, d in left.items() if d["parent"] is None or d["parent"] in self.bones]
            if not now:
                raise BodyError("El esqueleto del cuerpo está dañado.")
            for b in now:
                d = left.pop(b)
                self.bones[b] = {"parent": d["parent"], "head": np.array(sk["joints"][d["head"]]), "tail": np.array(sk["joints"][d["tail"]])}
        with open(os.path.join(folder, "rigs", "default_weights.mhw"), encoding="utf-8") as f:
            w = json.load(f)["weights"]
        total = np.zeros(len(self.v))
        self.weights = {}
        for b, rows in w.items():
            if b in self.bones and rows:
                i, k = np.array([r[0] for r in rows], np.int64), np.array([r[1] for r in rows], float)
                self.weights[b] = (i, k)
                np.add.at(total, i, k)
        for b, (i, k) in self.weights.items():
            self.weights[b] = (i, k / total[i])
        self.loose = np.nonzero(total == 0)[0]                                               # sin peso: van con la raíz


@functools.lru_cache(maxsize=2)
def base(folder: str | None = None) -> Base:
    folder = folder or source.root()
    if not source.ready(folder):
        raise BodyError("Falta el cuerpo 3D: hay que descargarlo antes.")
    return Base(folder)


@functools.lru_cache(maxsize=600)
def target(folder: str, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Una forma: (puntos, cuánto se mueve cada uno en mm)."""
    with open(os.path.join(folder, "targets", *name.split("/")) + ".target", encoding="utf-8") as f:
        rows = [r.split() for r in f if r[:1].isdigit()]
    if not rows:
        return np.zeros(0, np.int64), np.zeros((0, 3))
    a = np.array(rows, float)
    return a[:, 0].astype(np.int64), a[:, 1:4] * MM


def _add(v: np.ndarray, folder: str, name: str, k: float) -> None:
    if k:
        i, d = target(folder, name)
        v[i] += d * k


def adult(spec: dict) -> None:
    """Se comprueba otra vez donde importa: lo que no es de adulto no pasa."""
    if spec.get("child") or not HEIGHTS[0] <= float(spec.get("height_mm") or 0) <= HEIGHTS[1]:
        raise BodyError("Esto solo se puede hacer con un cuerpo adulto.")


def _three(x: float, names) -> list[tuple[str, float]]:
    """Cuánto pesa cada una de tres formas (poco, medio, mucho) para un valor de 0 a 1."""
    lo, mid, hi = max(0.0, 1 - 2 * x), 1 - abs(2 * x - 1), max(0.0, 2 * x - 1)
    return [(n, k) for n, k in zip(names, (lo, mid, hi)) if k > 0]


# ------------------------------------------------------------------ la figura
class Figure:
    """Un cuerpo ya formado, de pie en la postura de partida. `v`: todos los puntos, también los de ayuda (articulaciones, prenda)."""

    def __init__(self, b: Base, spec: dict, v: np.ndarray):
        self.base, self.spec, self.v = b, spec, v

    @property
    def body(self) -> np.ndarray:
        return self.v[:self.base.nb]

    def joint(self, bone: str, end: str = "head") -> np.ndarray:
        return self.v[self.base.bones[bone][end]].mean(axis=0)

    def measures(self) -> dict:
        """En mm: altura, contornos como los toma una cinta (por fuera, sin hundirse) y largos entre articulaciones."""
        y = self.body[:, 1]
        t = tris(self.base.quads)
        trunk = t[(limb(self.base)[t] <= 0.5).all(axis=1)]
        up = np.array([0.0, 1, 0])
        crotch, neck = self.joint("upperleg01.L")[1], self.joint("clavicle.L")[1]
        hs = np.linspace(crotch, neck, 90)
        c = np.array([_tape(self.v, trunk, up * h, up) for h in hs])
        r = (hs - crotch) / (neck - crotch)

        def band(a, z, how):
            k = np.nonzero((r >= a) & (r <= z))[0]
            return float(c[k[how(c[k])]])

        def round_(a, z, at):
            a, z = self.joint(a), self.joint(z)
            n = (z - a) / np.linalg.norm(z - a)
            p = a + (z - a) * at
            near = t[np.linalg.norm(self.v[t].mean(axis=1) - p, axis=1) < 260]
            return _tape(self.v, near, p, n, 130)

        def span(a, z):
            return float(np.linalg.norm(self.joint(z) - self.joint(a)))
        return {"height": float(np.ptp(y)), "chest": band(0.58, 0.80, np.argmax), "waist": band(0.25, 0.55, np.argmin),
                "hips": band(-0.01, 0.25, np.argmax), "arm": round_("upperarm01.L", "lowerarm01.L", 0.5),
                "forearm": round_("lowerarm01.L", "wrist.L", 0.25), "wrist": round_("lowerarm01.L", "wrist.L", 0.95),
                "thigh": round_("upperleg01.L", "lowerleg01.L", 0.4), "calf": round_("lowerleg01.L", "foot.L", 0.3),
                "arm_length": span("upperarm01.L", "lowerarm01.L"), "forearm_length": span("lowerarm01.L", "wrist.L"),
                "thigh_length": span("upperleg01.L", "lowerleg01.L"), "calf_length": span("lowerleg01.L", "foot.L")}


def tris(q: np.ndarray) -> np.ndarray:
    return np.stack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]], 1).reshape(-1, 3)


@functools.lru_cache(maxsize=2)
def limb(b: Base) -> np.ndarray:
    """Cuánto es de los brazos cada punto, de 0 a 1."""
    k = np.zeros(len(b.v))
    for n, (i, w) in b.weights.items():
        if n.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal")):
            np.add.at(k, i, w)
    return k


def _tape(v: np.ndarray, t: np.ndarray, p: np.ndarray, n: np.ndarray, reach: float = 1e9) -> float:
    """Lo que marca una cinta alrededor del corte por el plano que pasa por `p`."""
    import cv2
    d = (v - p) @ n
    a, b = t.reshape(-1), np.roll(t, -1, axis=1).reshape(-1)
    k = (d[a] < 0) != (d[b] < 0)
    if k.sum() < 3:
        return 0.0
    a, b = a[k], b[k]
    q = v[a] + (v[b] - v[a]) * (d[a] / (d[a] - d[b]))[:, None] - p
    q = q[np.linalg.norm(q, axis=1) < reach]
    e = np.cross(n, [0.0, 0, 1] if abs(n[2]) < 0.9 else [1.0, 0, 0])
    e /= np.linalg.norm(e)
    h = cv2.convexHull(np.column_stack([q @ e, q @ np.cross(n, e)]).astype(np.float32))
    return float(cv2.arcLength(h, True))


def figure(spec: dict | None = None, folder: str | None = None) -> Figure:
    s, b = clean(spec), base(folder)
    v, f, sex = b.v.copy(), b.folder, s["sex"]
    for name, k in zip(("african", "asian", "caucasian"), s["features"]):
        _add(v, f, f"macrodetails/{name}-{sex}-young", k)
    mix = [(f"{m}-{w}", km * kw) for m, km in _three(s["muscle"], ("minmuscle", "averagemuscle", "maxmuscle"))
           for w, kw in _three(s["weight"], ("minweight", "averageweight", "maxweight"))]
    for n, k in mix:
        _add(v, f, f"macrodetails/universal-{sex}-young-{n}", k)
        p = 2 * s["proportions"] - 1
        _add(v, f, f"macrodetails/proportions/{sex}-young-{n}-{'ideal' if p > 0 else 'uncommon'}proportions", k * abs(p))
        if sex == "female":
            for c, kc in _three(s["bust"], ("mincup", "averagecup", "maxcup")):
                for r, kr in _three(s["firm"], ("minfirmness", "averagefirmness", "maxfirmness")):
                    if (c, r) != ("averagecup", "averagefirmness"):
                        _add(v, f, f"breast/female-young-{n}-{c}-{r}", k * kc * kr)
    for k, x in s["shape"].items():
        for t in SLIDERS[k][1]:
            _add(v, f, f"{t}-{'incr' if x > 0 else 'decr'}", abs(x))
    low, tall = np.zeros_like(v), np.zeros_like(v)
    for n, k in mix:
        _add(low, f, f"macrodetails/height/{sex}-young-{n}-minheight", k)
        _add(tall, f, f"macrodetails/height/{sex}-young-{n}-maxheight", k)
    v = _to_height(v, low, tall, s["height_mm"], b.nb)
    v[:, 1] -= v[:b.nb, 1].min()
    out = Figure(b, s, v)
    if s.get("toon"):
        from body3d import toon
        v = toon.apply(out, s["toon"])
        v *= s["height_mm"] / float(np.ptp(v[:b.nb, 1]))
        v[:, 1] -= v[:b.nb, 1].min()
        out = Figure(b, s, v)
        if toon.heads(out) < toon.HEADS - .01 or toon.legs(out) < toon.LEGS:
            raise BodyError("El cuerpo común es el de una persona adulta: estas medidas son de muñeco.")
    return out


def _to_height(v, low, tall, want: float, nb: int) -> np.ndarray:
    """La altura pedida, exacta: con las formas de alto y bajo hasta donde llegan; lo poco que falte, a escala."""
    def high(x):
        d = tall * x if x > 0 else low * -x
        return float(np.ptp(v[:nb, 1] + d[:nb, 1]))
    a, z = -1.0, 1.0
    for _ in range(40):
        m = (a + z) / 2
        a, z = (m, z) if high(m) < want else (a, m)
    x = (a + z) / 2
    v = v + (tall * x if x > 0 else low * -x)
    return v * (want / float(np.ptp(v[:nb, 1])))
