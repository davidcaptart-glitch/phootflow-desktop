"""Las asas de una operación ya hecha, sin Qt (D-507): dónde se tira de ella, hacia dónde y qué medida cambia. Una sola idea para todas: se cambia la operación
que hay, nunca se añade otra.

`of(pieza, operación, visto, marcos, comunes)` → [`Grip`]. `Grip.value_at(rayo)` da la medida para donde está el ratón (desde `grab`), `Grip.at_value(v)` dónde
queda el asa y `put(pieza, asa, valor)` la escribe en la receta (si era un parámetro, cambia el parámetro). No comprueban si cabe: eso lo dice el motor al probar.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import doc as D
from . import gestures as G
from . import holes as HO
from . import params as PA
from . import sketch_edit as SE

WHOLE = ("copias", "dientes")                                  # lo que se cuenta: siempre entero
AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


@dataclass
class Grip:
    fid: str
    key: str                                                   # la medida que cambia; en «spot», el punto del croquis
    kind: str                                                  # line: por una recta · turn: alrededor de un eje · share: cuántas caben en la vuelta · spot: en su plano
    at: np.ndarray
    value: float
    name: str                                                  # el paso de deshacer
    dir: np.ndarray = field(default_factory=lambda: np.zeros(3))      # hacia donde crece (recta), o el eje (giro)
    o: np.ndarray = field(default_factory=lambda: np.zeros(3))        # un punto del eje
    gain: float = 1.0                                          # cuánto cambia la medida por mm (o por grado)
    pre: str = ""
    unit: str = "mm"
    least: float = 0.0                                         # la medida no baja de aquí
    most: float = math.inf
    step: float = 1.0
    sign: float = 1.0                                          # la receta la guarda con signo; aquí siempre se ve en positivo
    sketch: str = ""
    drag: SE.Drag | None = None
    frame: dict | None = None
    write: object = None                                       # cómo se guarda, si no es una clave de su operación: (pieza, valor o lo escrito)

    # --- el ratón
    def _where(self, ray):
        o, u = (np.asarray(v, float) for v in ray)
        u = u / np.linalg.norm(u)
        if self.kind == "line":
            c = float(u @ self.dir)
            if 1 - c * c < 1e-4:                               # se mira de frente: no se puede saber
                return None
            w = self.at - o
            return (c * float(u @ w) - float(self.dir @ w)) / (1 - c * c)
        n = self.dir if self.kind != "spot" else np.cross(self.frame["x"], self.frame["y"])
        k = float(u @ n)
        s = float((self.at - o) @ n) / k if abs(k) > 0.03 else -1.0
        if s <= 0:
            return None
        q = o + u * s
        if self.kind == "spot":
            q = q - np.array(self.frame["o"], float)
            return np.array([float(q @ np.array(self.frame[k], float)) for k in "xy"])
        a, b = self._arms()
        q = q - self.o
        return math.degrees(math.atan2(float(q @ b), float(q @ a)))

    def _arms(self):
        a = self.at - self.o
        a = a - self.dir * float(a @ self.dir)
        a = a / max(float(np.linalg.norm(a)), 1e-12)
        return a, np.cross(self.dir, a)

    def grab(self, ray) -> bool:
        """Donde se coge: lo que se mueva el ratón cuenta desde ahí."""
        self.g0 = self.last = self._where(ray)
        self.turned = 0.0
        return self.g0 is not None

    def value_at(self, ray, step: float | None = None):
        """La medida para donde está el ratón; `step` = 0 sin imán. None = no se puede saber desde esa vista."""
        w = self._where(ray)
        if w is None:
            return None
        step = self.step if step is None else step
        if self.kind == "spot":
            return self.drag.to(w - self.g0, step)
        if self.kind == "line":
            v = self.value + self.gain * (w - self.g0)
        else:
            self.turned += (w - self.last + 180) % 360 - 180
            self.last = w
            v = self.value + self.gain * self.turned
            if self.kind == "share":                           # la primera copia, más cerca o más lejos: caben más o menos
                full = self.gain0
                v = full / max(full / self.value + self.turned, 1.0)
        if self.unit in WHOLE:
            v = round(v)
        elif step:
            v = round(v / step) * step
        return float(min(max(v, self.least), self.most))

    gain0 = 360.0

    def at_value(self, v) -> np.ndarray:
        if self.kind == "spot":
            p = v.sk and next(e["p"] for e in v.sk["entities"] if e["id"] == self.key)
            return np.array(self.frame["o"], float) + p[0] * np.array(self.frame["x"], float) + p[1] * np.array(self.frame["y"], float)
        if self.kind == "line":
            return self.at + self.dir * (v - self.value) / self.gain
        a = math.radians((v - self.value) / self.gain if self.kind == "turn" else self.gain0 / v - self.gain0 / self.value)
        return self.o + turn(self.at - self.o, self.dir, a)

    def text(self, v) -> str:
        if self.kind == "spot":
            return ""
        n = f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        return self.pre + n + (self.unit if self.unit == "°" else " " + self.unit)


def turn(v, u, a: float) -> np.ndarray:
    """`v` girado `a` radianes alrededor de `u`."""
    v = np.asarray(v, float)
    return v * math.cos(a) + np.cross(u, v) * math.sin(a) + u * float(u @ v) * (1 - math.cos(a))


def _face(shown, name: str):
    return next((f for f in shown.faces if name in f["names"]), None)


def _near(shown, i: int, p) -> tuple[np.ndarray, float]:
    """El punto de la cara `i` más cercano a `p`, y a cuánto."""
    t = shown.pos[shown.tri[shown.face == i]].astype(float)
    n = 8
    w = np.array([(a / n, b / n, 1 - (a + b) / n) for a in range(n + 1) for b in range(n + 1 - a)])
    q = np.einsum("kj,tjc->tkc", w, t).reshape(-1, 3)
    d = np.linalg.norm(q - p, axis=1)
    k = int(d.argmin())
    return q[k], float(d[k])


def _lift(fr: dict, p) -> np.ndarray:
    return np.array(fr["o"], float) + p[0] * np.array(fr["x"], float) + p[1] * np.array(fr["y"], float)


def _middle(sk: dict) -> tuple:
    q = np.array([e["p"] for e in sk["entities"] if e["type"] == "point"], float)
    return tuple((q.min(axis=0) + q.max(axis=0)) / 2)


def _axis(shown, d):
    """(punto, dirección) de un eje de la receta, o None."""
    if isinstance(d, str) and d in AXES:
        return np.zeros(3), np.array(AXES[d])
    if isinstance(d, dict) and "face" in d:
        names = set(d["face"].get("names") or [])
        f = next((f for f in shown.faces if f.get("axis") and names & set(f["names"])), None)
        return (np.array(f["at"], float), np.array(d.get("d") or f["axis"], float)) if f else None
    return (None, np.array(d["d"], float)) if isinstance(d, dict) and d.get("d") else None


def of(part: dict, fid: str, shown, frames: dict, common: dict | None = None) -> list[Grip]:
    """Las asas de una operación, según lo que hace. [] = de esa no se tira."""
    f = next((f for f in part["features"] if f["id"] == fid), None)
    if f is None or shown is None or f.get("off") or f["type"] not in KINDS:
        return []
    try:
        vals = D.values(part, common)
        return [g for g in KINDS[f["type"]](part, f, shown, frames or {}, vals, common or {}) if g is not None and np.isfinite(g.at).all()]
    except (PA.ParamError, SE.SketchError, ValueError, KeyError, TypeError, StopIteration):
        return []


def _extrude(part, f, shown, frames, vals, common):
    fr = frames.get(f["sketch"])
    if f.get("through") or fr is None:
        return []
    d = PA.number(f["distance"], vals)
    s = 1.0 if d >= 0 else -1.0
    n = np.array(fr["n"], float) * s
    top = _face(shown, f["id"] + "/end")
    at = np.array(top["center"], float) if top else _lift(fr, _middle(SE.look(D.get(part, f["sketch"])["sketch"], vals)[0])) + n * abs(d)
    return [Grip(f["id"], "distance", "line", at, abs(d), "Cambiar la altura", dir=n, least=0.01, sign=s)]


def _hole(part, f, shown, frames, vals, common):
    fr = frames.get(f["sketch"])
    if fr is None:
        return []
    sk = SE.look(D.get(part, f["sketch"])["sketch"], vals)[0]
    pts = [e for e in sk["entities"] if e["type"] == "point" and not e.get("construction")]
    pts = [e for e in pts if not f.get("centers") or e["id"] in f["centers"]][:24]
    dia = HO.resolve(f, vals)["diameter"]
    out = []
    if pts and not f.get("thread"):                            # con rosca, su diámetro lo dice la rosca
        x = np.array(fr["x"], float)
        out.append(Grip(f["id"], "diameter", "line", _lift(fr, pts[0]["p"]) + x * dia / 2, dia, "Cambiar el diámetro", dir=x, gain=2.0, pre="Ø ", least=0.1))
    for e in pts:
        out.append(Grip(f["id"], e["id"], "spot", _lift(fr, e["p"]), 0.0, "Mover el agujero", sketch=f["sketch"], frame=fr,
                        drag=SE.Drag(part, f["sketch"], e["id"], common)))
    return out


def _edge(part, f, shown, frames, vals, common):
    key, word = ("radius", "round") if f["type"] == "fillet" else ("distance", "chamfer")
    v, best = PA.number(f[key], vals), None
    for e in f.get("edges") or []:
        near = np.array(e.get("near") or [math.nan] * 3, float)
        for i, face in enumerate(shown.faces):
            if any(n.startswith(f"{f['id']}/{word}/{e.get('id')}") for n in face["names"]):
                p, d = _near(shown, i, near)
                if 1e-6 < d < 5 * v and (best is None or d < best[1]):
                    best = (p, d, near)
    if best is None:
        return []
    p, d, near = best
    return [Grip(f["id"], key, "line", p, v, "Cambiar el redondeo" if word == "round" else "Cambiar el chaflán", dir=(p - near) / d, gain=v / d,
                 pre="R " if word == "round" else "", least=0.1, step=0.5)]


def _revolve(part, f, shown, frames, vals, common):
    fr, sk = frames.get(f["sketch"]), SE.look(D.get(part, f["sketch"])["sketch"], vals)[0]
    if fr is None or isinstance(f.get("axis"), dict):
        return []
    if f["axis"] in ("X", "Y"):
        p, q = (0.0, 0.0), (1.0, 0.0) if f["axis"] == "X" else (0.0, 1.0)
    else:
        e = next(e for e in sk["entities"] if e["id"] == f["axis"])
        p, q = SE._ends(sk, e)
    a = PA.number(360 if f.get("angle") is None else f["angle"], vals)
    s = 1.0 if a >= 0 else -1.0
    o = _lift(fr, p)
    u = _lift(fr, q) - o
    u = u / np.linalg.norm(u) * s
    end = _face(shown, f["id"] + "/end")
    at = np.array(end["center"], float) if end else o + turn(_lift(fr, _middle({"entities": [e for e in sk["entities"] if e["id"] not in _of_line(sk, f["axis"])]})) - o, u,
                                                             math.radians(abs(a)))
    return [Grip(f["id"], "angle", "turn", at, abs(a), "Cambiar el giro", dir=u, o=o, unit="°", least=1.0, most=360.0, step=15.0, sign=s)]


def _of_line(sk: dict, eid: str) -> set:
    return set(SE.points_of(next((e for e in sk["entities"] if e["id"] == eid), {"id": "", "type": "point"})))


def _own(part, f, shown) -> np.ndarray | None:
    """El centro de lo que se repite."""
    if f["of"] == "body":
        return (shown.pos.min(axis=0).astype(float) + shown.pos.max(axis=0)) / 2
    c = [x["center"] for x in shown.faces if any(n.split("/", 1)[0] in f["of"] for n in x["names"])]
    return np.array(c, float).mean(axis=0) if c else None


def _linear(part, f, shown, frames, vals, common):
    ax, own = _axis(shown, f["dir"]), _own(part, f, shown)
    n, step = round(PA.number(f["count"], vals)), PA.number(f["step"], vals)
    if ax is None or own is None:
        return []
    u = ax[1] / np.linalg.norm(ax[1]) * (1.0 if step >= 0 else -1.0)
    if f["of"] == "body":                                      # el centro de la pieza entera ya cuenta con las copias
        own = own - u * abs(step) * (n - 1) / 2
    return [Grip(f["id"], "count", "line", own + u * abs(step) * (n - 1), n, "Cambiar las copias", dir=u, gain=1 / abs(step), unit="copias", least=2, most=500)]


def _circular(part, f, shown, frames, vals, common):
    ax, own = _axis(shown, f["axis"]), _own(part, f, shown)
    if ax is None or ax[0] is None or own is None or f["of"] == "body":
        return []
    n, a = round(PA.number(f["count"], vals)), PA.number(360 if f.get("angle") is None else f["angle"], vals)
    u = ax[1] / np.linalg.norm(ax[1]) * (1.0 if a >= 0 else -1.0)
    if np.linalg.norm(np.cross(own - ax[0], u)) < 1e-6:
        return []
    if abs(a) >= 360 - 1e-9:                                   # la vuelta entera: se tira de la primera copia
        return [Grip(f["id"], "count", "share", ax[0] + turn(own - ax[0], u, math.radians(360 / n)), n, "Cambiar las copias", dir=u, o=ax[0], unit="copias", least=2, most=360)]
    one = abs(a) / (n - 1)
    return [Grip(f["id"], "angle", "turn", ax[0] + turn(own - ax[0], u, math.radians(abs(a))), abs(a), "Cambiar el reparto", dir=u, o=ax[0], unit="°", least=1.0,
                 most=359.0, step=min(15.0, max(1.0, round(one))), sign=1.0 if a >= 0 else -1.0)]


def _flange(part, f, shown, frames, vals, common):
    def got(what):
        return next((x for x in shown.faces if any(n.startswith(f["id"] + "/") and n.endswith("/side/" + what) for n in x["names"])), None)
    tip, inside, bend = got("tip"), got("in"), got("bend_in")
    if tip is None or tip["kind"] != "plane":
        return []
    n = np.array(tip["frame"]["n"], float)
    out = [Grip(f["id"], "length", "line", np.array(tip["center"], float), PA.number(f["length"], vals), "Cambiar el largo de la pestaña", dir=n, least=0.5)]
    if inside and bend and bend.get("axis"):
        at, o, u = np.array(inside["center"], float), np.array(bend["at"], float), np.array(bend["axis"], float)
        if float(np.cross(u, at - o) @ np.array(inside["frame"]["n"], float)) < 0:
            u = -u
        out.append(Grip(f["id"], "angle", "turn", at, PA.number(90 if f.get("angle") is None else f["angle"], vals), "Cambiar el ángulo de la pestaña", dir=u, o=o, unit="°",
                        least=1.0, most=179.0, step=15.0))
    return out


def _gear(part, f, shown, frames, vals, common):
    """El ancho; en una rueda recta, también los dientes y, si engrana con otra, por qué lado."""
    from . import gear_pair as GP
    top, all_ = _face(shown, f["id"] + "/end"), GP.solved(part, common)
    s = all_.get(f["id"])
    if s is None or top is None or s["gear"] not in ("spur", "rack", "worm"):
        return []
    n, c = np.array(top["frame"]["n"], float), np.array(top["center"], float)
    out = [Grip(f["id"], "width", "line", c, s["width"], "Cambiar el ancho", dir=n, least=0.1)]
    if s["gear"] != "spur":
        return out
    x, tip, m = np.array(top["frame"]["x"], float), s["tooth"]["tip"], s["module"]
    a = all_.get(f.get("mate"))
    base = _face(shown, f["mate"] + "/end") if a else None
    if a and base:
        o = np.array(base["center"], float)
        way = c - o - n * float((c - o) @ n)
        x = way / np.linalg.norm(way)
        side = np.cross(n, x)
        out.append(Grip(f["id"], "dir", "turn", c + side * tip * 0.6, PA.number(f.get("dir") or 0, vals), "Cambiar de lado el engranaje", dir=n, o=o, unit="°", least=-math.inf, step=15.0))
    if a is None or a["gear"] == "spur":                       # con pareja, al crecer también se aparta su eje: va el doble de deprisa
        out.append(Grip(f["id"], "teeth", "line", c + x * tip, s["teeth"], "Cambiar los dientes", dir=x, gain=1 / m if a else 2 / m, unit="dientes", least=5, most=500))
    return out


def _bend(part, f, shown, frames, vals, common):
    """El ángulo, tirando de lo que ha girado con la primera línea."""
    mine = f"{f['id']}/{f['lines'][0]}/" if f.get("lines") else f["id"] + "/"
    curl = next((x for x in shown.faces if x["kind"] == "cylinder" and any(n in (mine + "in", mine + "out") for n in x["names"])), None)
    flat = [x for x in shown.faces if x["kind"] == "plane" and any(n.startswith(mine) and "/side/" not in n[:len(mine) + 5] for n in x["names"])]
    if curl is None or not flat:
        return []
    u, o = np.array(curl["axis"], float), np.array(curl["at"], float)
    flat = [x for x in flat if abs(float(np.array(x["frame"]["n"], float) @ u)) < 1e-6 and
            abs(abs(float((np.array(x["center"], float) - o) @ np.array(x["frame"]["n"], float))) - curl["radius"]) < 1e-4] or flat[:1]
    x = max(flat, key=lambda x: x["area"])
    at, c = np.array(x["center"], float), np.array(curl["center"], float)
    if float(np.cross(u, at - o) @ (at - c)) < 0:              # al abrir más el ángulo, sigue alejándose del pliegue
        u = -u
    a = PA.number(90 if f.get("angle") is None else f["angle"], vals)
    return [Grip(f["id"], "angle", "turn", at, abs(a), "Cambiar el ángulo del pliegue", dir=u, o=o, unit="°", least=1.0, most=179.0, step=15.0, sign=1.0 if a >= 0 else -1.0)]


def _fold(part, f, shown, frames, vals, common):
    top = _face(shown, f["id"] + "/end")
    if top is None or top["kind"] != "plane":
        return []
    v = PA.number(f["length"], vals)
    return [Grip(f["id"], "length", "line", np.array(top["center"], float), v, "Cambiar el ancho de la chapa", dir=np.array(top["frame"]["n"], float), least=0.5,
                 gain=2.0 if f.get("both") else 1.0)]


KINDS = {"bend": _bend, "fold": _fold, "gear": _gear, "extrude": _extrude, "hole": _hole, "fillet": _edge, "chamfer": _edge, "revolve": _revolve, "linear": _linear, "circular": _circular, "flange": _flange}


def of_line(part: dict, line: str, member: str, common: dict | None = None) -> list[Grip]:
    """El largo de una línea de una pieza soldada, tirando de la punta que se movería. `member` = el trozo que la lleva, para decir si cabe."""
    from . import weld_sketch as WS
    w, vals = part["weld"], D.values(part, common)
    pts = WS.solved(w, vals)[0]
    ln = next((x for x in w["lines"] if x["id"] == line), None)
    if ln is None:
        return []
    long = math.dist(pts[ln["a"]], pts[ln["b"]])
    if long < 1e-6:
        return []
    more = WS.stretch(w, line, long + 1, vals)
    end = max((ln["a"], ln["b"]), key=lambda k: math.dist(more[k], pts[k]))
    rule = next((r["id"] for r in w.get("rules") or () if r["type"] == "length" and r["of"] == [line]), "")

    def write(p, value):
        x, now = p["weld"], D.values(p, common)
        start = WS.stretch(x, line, PA.number(value, now), now)
        if rule:
            WS.set_value(x, rule, value, now, start=start)
        else:                                                  # sin cota, solo se mueve; escribirla no la deja puesta
            WS.settle(x, now, start)
        got = WS.solved(x, now)[0]
        if abs(math.dist(got[ln["a"]], got[ln["b"]]) - PA.number(value, now)) > 1e-3:
            raise ValueError("Ese largo choca con otra medida: quita antes una")
    return [Grip(member or line, "length", "line", np.array(pts[end], float), long, "Cambiar el largo", dir=np.array(more[end], float) - np.array(pts[end], float), least=1.0,
                 write=write)]


def of_joint(joint: dict, at, way, value: float) -> list[Grip]:
    """La separación de una unión cara con cara. `at` = en la cara que se movería y `way` = hacia dónde crece la separación, en el ensamblaje."""
    def write(doc, v):
        j = next(x for x in doc["joints"] if x["id"] == joint["id"])
        if isinstance(v, float) and isinstance(j.get("distance"), (str, dict)):      # va con un parámetro: cambia el parámetro
            G._add_to(doc, j, "distance", round(v - value, 6))
        else:
            j["distance"] = round(v, 6) if isinstance(v, float) else v
    return [Grip(joint["id"], "distance", "line", np.array(at, float), value, "Cambiar la separación", dir=np.array(way, float), least=-math.inf, write=write)]


def put(part: dict, g: Grip, v, raw=None) -> str:
    """La medida nueva, en la receta. `raw` = lo escrito, si era una cuenta. Devuelve la operación."""
    if g.write:
        g.write(part, v if raw is None else raw)
        return g.fid
    if g.kind == "spot":
        SE.put(part, g.sketch, v.sk, v.params)
        return g.fid
    f = D.get(part, g.fid)
    if raw is not None:
        f[g.key] = raw if g.sign > 0 else -raw if isinstance(raw, (int, float)) else f"-({raw})"
    elif isinstance(f.get(g.key), (str, dict)):
        G._add_to(part, f, g.key, round((v - g.value) * g.sign, 6))
    else:
        f[g.key] = int(v) if g.unit in WHOLE else round(v * g.sign, 6)
    return g.fid


def same(a, b) -> bool:
    return a.sk == b.sk if isinstance(a, SE.Got) and isinstance(b, SE.Got) else not isinstance(a, SE.Got) and not isinstance(b, SE.Got) and abs(a - b) < 1e-9


__all__ = ["Grip", "of", "of_joint", "of_line", "put", "same", "turn"]
