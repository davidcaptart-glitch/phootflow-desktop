"""El cuerpo común (`body3d`) como sitio donde probar tatuajes (sin Qt).

    m = add(doc, {"sex": "male", "height_mm": 1800})      # un modelo del proyecto, sin archivo: solo su ficha
    b = Body(m)
    a = b.hit("lowerarm01.L", (1, 0, 0))                  # mirando al codo desde la izquierda de la persona
    p = b.surface.lay(a, 120, 400)
    sc = b.scene([(p, dibujo, 1.0)], {"elbow.L": 100})    # el mismo tatuaje con el brazo doblado

Se coloca siempre en la misma postura, de pie y con los brazos relajados (`PLACE`): ahí valen los milímetros. Al doblar, la tinta va con
la piel y se estira o se encoge con ella, como en una persona; `Body.report` dice cuánto.
"""
from __future__ import annotations

import copy
import functools

import cv2
import numpy as np

from body3d import figure as F
from body3d import garments as G
from body3d import pose as BP
from body3d import wear as W
from sculpt import mesh as M
from tattoo import ink as I
from tattoo import placement as PL
from tattoo.surface import Patch, Surface, SurfaceError

PLACE = BP.POSES["stand"][1]
UNDER = "En este cuerpo, el tatuaje queda debajo de la ropa: aquí no se ve. No se ha quitado; muévelo, vuelve al cuerpo de antes, elige otra prenda o pulsa «Sin ropa interior»."
WHOLE = 0.985                                # tapado hasta aquí, a todos los efectos no se ve


def auto_name(spec: dict) -> str:
    return f"{F.SEX[spec['sex']]} de {spec['height_mm'] / 10:.0f} cm"


def configure(m: dict, spec: dict, name: str = "") -> dict:
    """Cambia el cuerpo de un modelo del proyecto (D-319). Los tatuajes no se tocan: mismo sitio y mismos milímetros."""
    spec, was = F.clean(spec), F.clean(m["body"])
    if name:
        m["name"] = name
    elif m["name"] == auto_name(was):
        m["name"] = auto_name(spec)
    m["body"] = spec
    return m


def dressed(m: dict) -> bool:
    """De fábrica, con la ropa interior puesta: solo se quita si el proyecto lo dice (D-322)."""
    return m.get("underwear") is not False


def dress(m: dict, on: bool) -> dict:
    """El interruptor «Ropa interior». Los tatuajes no se tocan: los que quedan debajo se avisan y vuelven a verse al quitarla."""
    if on:
        m.pop("underwear", None)
    else:
        PL.usable(m)
        F.adult(F.clean(m["body"]))
        m["underwear"] = False
    return m


def add(doc: dict, spec: dict | None = None, name: str = "") -> dict:
    spec = F.clean(spec)                                                                     # solo cuerpos adultos: lo demás lo rechaza
    m = PL.clean_map({"kind": "body", "adult": True, "name": name or auto_name(spec), "body": spec, "pose": {}})
    doc["bodymaps"].append(m)
    return m


def garments(m: dict) -> dict:
    """La ropa interior elegida (D-532): {"top", "bottom"}. Un proyecto de antes, la de siempre."""
    return G.clean(F.clean(m["body"])["sex"], m.get("garments"))


def wear(m: dict, part: str, key: str) -> dict:
    """Cambia la prenda de arriba o la de abajo, por separado. Los tatuajes no se tocan."""
    PL.usable(m)
    F.adult(F.clean(m["body"]))
    sex = F.clean(m["body"])["sex"]
    if part not in ("top", "bottom") or key != G.BASE and key not in (G.TOPS if part == "top" else G.BOTTOMS)[sex]:
        raise SurfaceError("Esa prenda no es de este cuerpo.")
    now = {**(m["garments"] if isinstance(m.get("garments"), dict) else {}), part: key}
    now = {k: v for k, v in now.items() if v != G.BASE}
    m.pop("garments", None)
    if now:
        m["garments"] = now
    return m


@functools.lru_cache(maxsize=4)
def _topo(b, sex: str) -> str:
    return Surface.name_of(W._kit(b, sex).tri)


class Body:
    def __init__(self, m: dict, folder: str | None = None):
        PL.usable(m)
        if not isinstance(m.get("body"), dict):
            raise SurfaceError("Este modelo no es el cuerpo de PhootFlow.")
        self.map, self.figure = m, F.figure(m["body"], folder)
        self.bare = not dressed(m)
        self._models: list = []
        self._spots: tuple = (None, {})
        self._baked = None
        self.wear = None if self.bare else garments(m)
        d = self._model(PLACE)
        self.surface = Surface(d["skin"]["pos"], d["skin"]["tri"])

    def local(self, a: dict) -> dict:
        """El ancla de un tatuaje en este cuerpo. La piel es la misma malla con cualquier prenda y en mujer y hombre; un proyecto de antes de
        D-532 lleva la de su cuerpo vestido: el mismo trozo de piel."""
        if a.get("topo") == self.surface.topo:
            return a
        was = next((s for s in F.SEX if a.get("topo") == _topo(self.figure.base, s)), None)
        if was is None:
            return a                                                                         # de otro modelo: `Surface.check` lo dice
        return {**a, "topo": self.surface.topo, "tri": W.across(self.figure.base, int(a["tri"]), was, W.BARE)}

    def covered(self, patch, picture=None) -> float:
        """Qué parte del dibujo (0..1; con `picture`, de su tinta) queda bajo la prenda, por su corte de verdad."""
        deep = self._model(PLACE).get("depth")
        if deep is None or not len(patch.faces) or not (deep[self.surface.tri[patch.faces]] > 0).any():
            return 0.0                                                                       # lejos de la tela: nada que medir
        n = 90
        if getattr(patch, "under", None) is None:                                            # el sitio no cambia al dibujar: se cuenta una vez
            w, h = patch.size
            x, y = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n)
            f, bar = patch.find(np.column_stack([(x.ravel() - 0.5) * w, (0.5 - y.ravel()) * h]))
            patch.under = f >= 0, np.sum(deep[self.surface.tri[patch.faces[np.maximum(f, 0)]]] * bar, axis=1) > 0
        on, under = patch.under
        ink = np.ones(n * n) if picture is None else cv2.resize(picture[..., 3].astype(np.float32) / 255, (n, n), interpolation=cv2.INTER_AREA).ravel()
        ink = np.where(on, ink, 0.0)
        return float(ink[under].sum() / max(ink.sum(), 1e-9))

    def _model(self, pose) -> dict:
        """Las últimas posturas se guardan: al mover un tatuaje no cambian."""
        k = BP.clean(PLACE if pose is None else {**PLACE, **pose})
        for q, d in self._models:
            if q == k:
                return d
        self._models = [(k, W.model(self.figure, k, self.bare, self.wear)), *self._models[:2]]
        return self._models[0][1]

    def joint(self, bone: str, end: str = "head", pose=None) -> np.ndarray:
        ids = self.figure.base.bones[bone][end]
        k = BP.clean(PLACE if pose is None else {**PLACE, **pose})
        v = next((d["v"] for q, d in self._models if q == k), None)
        if v is not None:
            return v[ids].mean(axis=0)
        if self._spots[0] != k:                                                              # al arrastrar: todas las articulaciones de una vez, sin la piel
            every = [np.asarray(b[e]) for b in self.figure.base.bones.values() for e in ("head", "tail")]
            got = np.split(BP.some(self.figure, k, np.concatenate(every)), np.cumsum([len(x) for x in every])[:-1])
            keys = [(n, e) for n in self.figure.base.bones for e in ("head", "tail")]
            self._spots = (k, {q: x.mean(axis=0) for q, x in zip(keys, got)})
        return self._spots[1][(bone, end)]

    def hit(self, bone, side, up=None) -> dict | None:
        """El punto de la piel que se ve al mirar a una articulación (o a un punto en mm) desde `side`. `up`: hacia dónde va derecho."""
        c = self.joint(bone) if isinstance(bone, str) else np.asarray(bone, float)
        s = np.asarray(side, float)
        s = s / np.linalg.norm(s)
        for far in (80.0, 160.0, 400.0):                                                     # de cerca primero: que no se ponga otro miembro delante
            a = self.surface.hit(c + s * far, -s, *(() if up is None else (up,)))
            if a is not None and self._model(PLACE)["covered"][a["tri"]]:
                return None                                                                 # ahí está la prenda
            if a is not None and np.linalg.norm(self.surface.frame(a)[0] - c) < far:
                return a
        return None

    def _ring(self, bone: str, to: str, at: float):
        """El corte del miembro entre dos articulaciones: (centro, eje hacia la segunda, puntos de la vuelta (n, 2, 3), triángulos)."""
        a, z = self.joint(bone), self.joint(to)
        o, n = a + (z - a) * at, (z - a) / np.linalg.norm(z - a)
        s = self.surface
        t = s.wt[np.linalg.norm(s.p[s.wt].mean(axis=1) - o, axis=1) < np.linalg.norm(z - a) * 0.9]
        d = (s.p[t] - o) @ n
        cut = (d.min(1) < 0) & (d.max(1) >= 0)
        t, d = t[cut], d[cut]
        ids, w = np.unique(t, return_inverse=True)
        _n, of = M.components(w.reshape(-1, 3), len(ids))                                    # el plano también corta el muslo: solo la vuelta más cercana
        keep = (of == of[np.argmin(np.linalg.norm(s.p[ids] - o, axis=1))])[w.reshape(-1, 3)[:, 0]]
        t, d = t[keep], d[keep]
        ends = np.full((len(t), 3, 3), np.nan)
        for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
            c = (d[:, i] < 0) != (d[:, j] < 0)
            ends[c, k] = s.p[t[c, i]] + (s.p[t[c, j]] - s.p[t[c, i]]) * (d[c, i] / (d[c, i] - d[c, j]))[:, None]
        return o, n, ends[~np.isnan(ends[..., 0])].reshape(-1, 2, 3), t

    def around(self, bone: str, to: str, at: float = 0.5) -> float:
        """Lo que mide la vuelta al miembro, siguiendo la piel: el ancho de un brazalete que cierra justo. Junto a la axila o la ingle el
        corte coge también el torso."""
        e = self._ring(bone, to, at)[2]
        return float(np.linalg.norm(e[:, 1] - e[:, 0], axis=1).sum())

    def band(self, bone: str, to: str, at: float, height: float, side=(0.0, 0.0, 1.0)) -> Patch:
        """Un brazalete: da la vuelta entera, a nivel, y los dos cabos se encuentran detrás de `side`. Una tira recta (`lay`) no puede:
        el antebrazo se estrecha y la tira subiría al dar la vuelta. El dibujo mide `around` de ancho y mira derecho hacia `bone`."""
        o, n, e, t = self._ring(bone, to, at)
        s = self.surface
        mid = e.reshape(-1, 3).mean(axis=0)
        f = np.asarray(side, float) - n * (np.asarray(side, float) @ n)
        if np.linalg.norm(f) < 1e-6:
            raise SurfaceError("Un brazalete no puede empezar en la dirección del propio brazo.")
        f = f / np.linalg.norm(f)
        r = np.cross(-n, f)                                                                  # a la derecha de quien lo mira, con `bone` arriba

        def angle(p):
            return np.arctan2((p - mid) @ r, (p - mid) @ f)
        a = np.sort(angle(e), axis=1)
        ln, g = np.linalg.norm(e[:, 1] - e[:, 0], axis=1), np.linspace(-np.pi, np.pi, 1441)
        a = np.where((a[:, 1] - a[:, 0] > np.pi)[:, None], np.stack([a[:, 1], a[:, 0] + 2 * np.pi], 1), a)
        run = np.zeros(len(g))                                                               # largo de piel recorrido hasta cada ángulo
        for (p, q), w in zip(a, ln):
            for k in (0, -2 * np.pi):
                lo, hi = max(p + k, -np.pi), min(q + k, np.pi)
                if hi > lo:
                    run += np.clip((g - lo) / (q - p), 0, (hi - lo) / (q - p)) * w
        wide = float(run[-1])
        run -= wide / 2                                                                      # los cabos, justo detrás
        size = (wide, float(height))
        near = np.zeros(len(s.p), bool)
        d = (s.p - o) @ n
        near[np.abs(d) < height / 2] = True
        faces = np.nonzero(s.solid & near[s.wt].any(axis=1) | np.isin(s.wt, np.unique(t)).all(axis=1) & s.solid)[0]
        ids, w = np.unique(s.wt[faces], return_inverse=True)
        _n, of = M.components(w.reshape(-1, 3), len(ids))
        faces = faces[(of == of[np.argmin(np.linalg.norm(s.p[ids] - e[0, 0], axis=1))])[w.reshape(-1, 3)[:, 0]]]
        q = s.p[s.wt[faces]]
        x = np.interp(angle(q), g, run)
        x += np.round((x[:, :1] - x) / wide) * wide                                          # sin partir los triángulos de detrás
        at2 = np.stack([x, -(q - o) @ n], -1)
        fs, ats = [faces], [at2]
        for k in (-wide, wide):
            y = ats[0] + [k, 0]
            on = (y[..., 0].max(1) > -wide / 2) & (y[..., 0].min(1) < wide / 2)
            fs.append(faces[on])
            ats.append(y[on])
        return Patch(s, np.concatenate(fs), np.concatenate(ats), size)

    def lay(self, p: dict, quick: bool = False) -> Patch:
        """Una colocación del proyecto. Con `band` = {"bone", "to", "at", "side"}, da la vuelta como un brazalete."""
        k = p.get("band")
        if not isinstance(k, dict):
            out = PL.lay(self.surface, {**p, "anchor": self.local(p["anchor"])}, quick)
            if self._model(PLACE)["covered"][out.faces].all():
                raise SurfaceError(UNDER)
            return out
        return self.band(k["bone"], k["to"], float(k["at"]), p["size_mm"][1], k.get("side", (0.0, 0.0, 1.0)))

    def posed(self, pose=None) -> Surface:
        return self.surface.posed(self._model(pose)["skin"]["pos"])

    def report(self, patch, picture=None, pose=None) -> dict:
        """El informe de `placement.report` y, con una postura, lo que hace la piel al doblar: `longer`, lo que más se estira el dibujo
        (0.1 = 10 %), `covered`, la parte que tapa la prenda, y `creased_mm2`, la tinta que queda metida en un pliegue (la piel, a menos de la mitad)."""
        r = PL.report(patch, picture)
        r["longer"], r["creased_mm2"], r["covered"] = 0.0, 0.0, self.covered(patch, picture)
        if r["covered"] > WHOLE:
            raise SurfaceError(UNDER)
        if r["covered"] >= 0.01:
            r["notes"].insert(0, {"level": "info", "text": f"La prenda tapa un {r['covered'] * 100:.0f} % del tatuaje."})
            r["notes"].sort(key=lambda n: n["level"] != "error")
        if pose is None:
            return r
        step = max(0.5, max(patch.size) / 1200)
        f = patch.raster(step)
        ink = np.ones(f.shape) if picture is None else cv2.resize(picture[..., 3].astype(np.float32) / 255, f.shape[::-1], interpolation=cv2.INTER_AREA)
        on = (f >= 0) & (ink > 0.02)
        if on.any():
            s = patch.stretch(self.posed(pose))
            r["longer"] = max(0.0, float(np.percentile(s[f[on], 0], 99)) - 1)
            r["creased_mm2"] = float(ink[on][s[f[on], 1] < 0.5].sum()) * patch.size[0] * patch.size[1] / f.size
        if r["creased_mm2"] > 1:
            r["notes"].append({"level": "info", "text": "En esa postura la piel se pliega y parte del dibujo queda dentro del pliegue, como en una persona."})
        return r

    def scene(self, layers=(), pose=None, skin: dict | None = None, ppmm: float = 6.0) -> dict:
        """La escena tatuada en esa postura; vestida, salvo que se haya apagado «Ropa interior». `layers`: [(patch, dibujo, opacidad)], colocados sobre `surface`."""
        skin = skin or I.skin()
        if not layers:
            return W.scene(self._model(pose), skin)
        key = ([(id(p), id(a), op) for p, a, op in layers], skin, ppmm)
        if self._baked is None or self._baked[0] != key:                                     # la tinta se hace una vez; al doblar solo se mueve
            sc = W.scene(self._model(PLACE), skin)
            self.surface.parts = [{**self.surface.parts[0], "node": self._node(sc)["id"]}]
            self._baked = (key, I.tattooed(sc, self.surface, layers, ppmm), list(layers))    # con los dibujos, para que su id no se repita
        sc, d = copy.copy(self._baked[1]), self._model(pose)
        n, old = self._node(sc), W.scene(d, skin)
        prims = sc["meshes"][n["mesh"]]["prims"]
        own = d["skin"].get("show", d["skin"]["tri"])[np.unique(np.concatenate([p.faces for p, _a, op in layers if op > 0]))].reshape(-1) if len(prims) > 1 else None
        moved = [{**prims[0], "pos": d["skin"]["pos"], "nrm": d["skin"]["nrm"]}]
        moved += [{**q, "pos": d["skin"]["pos"][own], "nrm": d["skin"]["nrm"][own]} for q in prims[1:]]
        me = {n["mesh"]: {**sc["meshes"][n["mesh"]], "prims": moved}}
        for name in (W.EYES,) if self.bare else (W.WEAR, W.EYES):
            a, b = (next(x for x in y["nodes"] if x["name"] == name)["mesh"] for y in (sc, old))
            me[a] = {**sc["meshes"][a], "prims": [{**old["meshes"][b]["prims"][0], "mat": sc["meshes"][a]["prims"][0]["mat"]}]}
        sc["meshes"], sc["nodes"] = {**sc["meshes"], **me}, copy.deepcopy(sc["nodes"])
        return sc

    @staticmethod
    def _node(sc: dict) -> dict:
        return next(n for n in sc["nodes"] if n["name"] == W.SKIN)
