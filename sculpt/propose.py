"""La profundidad de partida de cada parte, por su tamaño y su sitio en el dibujo (sin Qt).

**Es una propuesta, no una lectura.** Un dibujo plano no dice cuánto sobresale nada; esto son costumbres de cómo se modela un
personaje: lo grande, redondo; lo de arriba que asoma por detrás, fino; los pies, hacia delante; lo pequeño y centrado, para
fuera. Cada parte lleva su porqué en `why`, para enseñarlo, y falla a menudo: una oreja y una pierna pueden medir lo mismo.
"""
from __future__ import annotations

import numpy as np

from . import volume as V
from .doc import Model, get
from .outline import Outline, clean


def _area(rings) -> float:
    return abs(sum(float(np.sum(r[:, 0] * np.roll(r[:, 1], -1) - np.roll(r[:, 0], -1) * r[:, 1])) / 2 for r in rings))


def propose(model: Model) -> dict[str, dict]:
    """{parte: {"set": lo que cambia, "why": por qué}}. No cambia nada."""
    info, out = {}, {}
    for p in model.doc["parts"]:
        r = clean(p["rings"])
        q = np.concatenate(r)
        lo, hi = q.min(axis=0), q.max(axis=0)
        info[p["id"]] = {"lo": lo, "hi": hi, "size": hi - lo, "c": (lo + hi) / 2, "area": _area(r), 
                         "wide": float((hi - lo).min()) if p["own"] else V.start_thickness(model.plan(p["id"]))}
    if not info:
        return out
    lo, hi = np.min([i["lo"] for i in info.values()], axis=0), np.max([i["hi"] for i in info.values()], axis=0)
    tall = max(float(hi[1] - lo[1]), 1e-9)
    big = max(info.values(), key=lambda i: i["area"])
    seen, axis = [], float(big["c"][0])
    for p in model.doc["parts"]:
        i = info[p["id"]]
        if p["own"]:                                      # ya no sale de su contorno: no hay nada que proponerle
            seen.append(p["id"])
            continue
        w, long, short = i["wide"], float(i["size"].max()), max(float(i["size"].min()), 1e-9)
        at = float(i["c"][1] - lo[1]) / tall
        s, why = {}, ""
        if p["seat"] != "plane" and p["on"] in info:
            u = info[p["on"]]
            centred = abs(i["c"][0] - u["c"][0]) < 0.06 * u["size"][0]
            middle = 0.2 < (i["c"][1] - u["lo"][1]) / max(u["size"][1], 1e-9) < 0.75
            full = i["area"] / max(float(i["size"][0] * i["size"][1]), 1e-9)
            if long > 2.2 * short:
                s, why = {"thickness": 0.9 * w}, "Es alargada y va encima de otra: la dejo como un cordón."
            elif centred and middle and long < 0.2 * u["size"][0] and long < 1.5 * short:
                s, why = {"thickness": 1.3 * w, "depth": 0.1 * w}, "Es pequeña y va en el centro: la saco hacia fuera, como una nariz o un botón."
            elif full > 0.87 or _corners(p) >= 4:
                s, why = {"thickness": 0.2 * w, "inflate": 0.25}, "Tiene esquinas y lados rectos: la dejo plana, como un bolsillo."
            else:
                s, why = {"thickness": 0.45 * w}, "Va encima de otra: le doy poco grosor y sigue su curva."
        else:
            behind = [q for q in seen if info[q]["area"] > 1.5 * i["area"] and _touch(info[q], i)]
            if i["area"] >= 0.5 * big["area"]:
                s, why = {"thickness": 0.85 * w}, "Es de lo más grande: redonda, algo menos que una bola."
            elif at > 0.68:
                s, why = {"thickness": 0.4 * w, "inflate": 0.8}, "Asoma arriba y es pequeña: fina, como una oreja, una hoja o el pelo."
            elif at < 0.15 and i["size"][1] < 0.2 * tall:
                s, why = {"thickness": 1.2 * w, "depth": 0.22 * w, "back": 0.8}, "Está abajo del todo: más gruesa y hacia delante, como un pie."
            elif behind:
                s, why = {"thickness": 0.85 * w, "depth": 0.2 * w}, "Va delante de otra más grande: la adelanto un poco."
            else:
                s, why = {"thickness": 0.8 * w}, "Un volumen redondo, tan grueso como ancho."
            seen.append(p["id"])
        side = _one_side(i, p, axis, info)
        if side is not None:
            s, why = {**s, "mirror": side}, why + " Solo está a un lado: la repito al otro."
        full = {"thickness": 0.0, "inflate": 1.0, "back": 1.0, "depth": 0.0, **s}
        full["thickness"], full["depth"] = round(full["thickness"], 1) or round(w, 2), round(full["depth"], 1)
        out[p["id"]] = {"set": full, "why": why}
    return out


def _one_side(i: dict, p: dict, axis: float, info: dict) -> float | None:
    """El eje, si la parte está entera a un lado y al otro no hay ninguna parecida."""
    if p["mirror"] is not None or not (i["lo"][0] > axis or i["hi"][0] < axis):
        return None
    twin = np.array([2 * axis - i["c"][0], i["c"][1]])
    near = 0.35 * float(i["size"].max())
    if any(q is not i and np.abs(q["c"] - twin).max() < near and 0.5 < q["area"] / i["area"] < 2 for q in info.values()):
        return None
    return round(axis, 3)


def _corners(p: dict) -> int:
    return len(Outline(clean(p["rings"])).corners())


def area(p: dict) -> float:
    """Lo que ocupa una parte en el dibujo, en mm²."""
    return _area(clean(p["rings"]))


def _touch(a: dict, b: dict) -> bool:
    return bool((a["lo"] < b["hi"]).all() and (b["lo"] < a["hi"]).all())


def apply(model: Model, got: dict | None = None) -> dict[str, dict]:
    """Pone la propuesta en las partes, sin hacer aún las mallas, y la devuelve."""
    got = got or propose(model)
    for pid, g in got.items():
        p = get(model.doc, pid)
        for k, v in g["set"].items():
            if k in V.RECIPE:
                p["recipe"][k] = v
            else:
                p[k] = v
        p["why"] = g["why"]
    return got


def axis_of(model: Model) -> float:
    """La x del plano de simetría: la de las partes que ya la tienen o el centro de la más grande."""
    ax = next((p["mirror"] for p in model.doc["parts"] if p["mirror"] is not None), None)
    if ax is not None:
        return float(ax)
    best = max(model.doc["parts"], key=lambda p: _area(clean(p["rings"])), default=None)
    if best is None:
        return 0.0
    x = np.concatenate(clean(best["rings"]))[:, 0]
    return round(float(x.min() + x.max()) / 2, 3)
