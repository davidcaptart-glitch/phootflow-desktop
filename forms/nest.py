"""Reparto de piezas para láser en planchas de una medida (tanda 3: fichas 163, 265 y 517). Sin ventana.

Se colocan las **cajas** de las piezas, giradas 90° si se deja, con MaxRects (`dtf.sheet`) y varias ordenaciones; gana la que gasta menos planchas y, a
igualdad, la que deja más libre la última. Es una propuesta: no mete una pieza en el hueco de otra ni aprovecha su forma.
Los ejes: `x` a lo largo de la plancha, `y` a lo ancho, con el cero en su esquina de abajo a la izquierda.
"""
from __future__ import annotations

import copy
import json
import math
import os

from dtf.sheet import EPS, ORDERS, MaxRects
from sketch2d import geom as GE
from sketch2d import model as M
from sketch2d import profile as PF

from . import laser as L
from . import sheet as S
from .sheet import num

DEFAULT = {"size": [2000.0, 1000.0], "gap": 5.0, "margin": 10.0, "grain": False}         # punto de partida: la separación y el borde los dice el taller
SIZES = ((2000, 1000), (2500, 1250), (3000, 1500))                                        # medidas corrientes de chapa; se puede escribir otra
MOST = 2000                                                                               # piezas de una vez


def clean(s) -> dict:
    out = copy.deepcopy(DEFAULT)
    s = s if isinstance(s, dict) else {}

    def ok(v, lo, hi):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi
    z = s.get("size")
    if isinstance(z, list) and len(z) == 2 and all(ok(v, 10, 20000) for v in z):
        out["size"] = [float(max(z)), float(min(z))]
    for k in ("gap", "margin"):
        if ok(s.get(k), 0, 500):
            out[k] = float(s[k])
    out["grain"] = s.get("grain") is True
    return out


def _path(cfg: str) -> str:
    return os.path.join(cfg, "forms", "planchas.json")


def load(cfg: str) -> dict:
    """Las últimas que se usaron."""
    try:
        with open(_path(cfg), encoding="utf-8") as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return clean(None)


def remember(cfg: str, s: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_path(cfg)), exist_ok=True)
        with open(_path(cfg), "w", encoding="utf-8") as f:
            json.dump(clean(s), f)
    except OSError:
        pass


def turned(sk: dict) -> dict:
    """El mismo croquis, girado 90° a la izquierda."""
    out = copy.deepcopy(sk)
    for e in out["entities"]:
        for k in ("p", "major"):
            if k in e:
                e[k] = [-e[k][1], e[k][0]]
        if "poles" in e:
            e["poles"] = [[-y, x] for x, y in e["poles"]]
    return out


def area(sk: dict) -> float | None:
    """Lo que ocupa de verdad una pieza, en mm²; None si su contorno no se deja medir."""
    only = {**sk, "entities": [e for e in sk["entities"] if e["type"] == "point" or e.get("layer") not in (L.MARKS, S.UP, S.DOWN)]}
    try:
        p = PF.profiles(only)
    except ValueError:
        return None
    return sum(PF.region_area(p, r) for r in p.regions) if p.regions else None


def _try(todo: list, W: float, H: float, gap: float) -> list[list]:
    """[(fila, x, y, girada, largo, ancho)] de cada plancha, llenándolas en ese orden: cada pieza, en la primera donde cabe."""
    sheets: list[tuple[MaxRects, list]] = []
    for i, a, b, turn in todo:
        for free, on in [*sheets, (None, None)]:
            if free is None:
                free, on = MaxRects(0.0, 0.0, H + gap, W + gap), []                       # el lado corto manda: lo que sobra queda al final del largo
                sheets.append((free, on))
            f = free.find(b + gap, a + gap, turn)
            if f:
                _k, y, x, rw, rh, r = f
                free.place(y, x, rw, rh)
                on.append((i, x, y, r, rh - gap, rw - gap))
                break
    return [on for _f, on in sheets]


def plan(rows: list[dict], s: dict) -> dict:
    """{sheets: [{group, n, of, items: [{row, x, y, turn, w, h}], used, until}], bad: [texto], size}. `used` = parte aprovechada (0..1, None si no se
    sabe); `until` = hasta dónde se llena, a lo largo."""
    from .laser_out import groups
    s = clean(s)
    W, H = s["size"][0] - 2 * s["margin"], s["size"][1] - 2 * s["margin"]
    out = {"sheets": [], "bad": [], "size": s["size"], "margin": s["margin"]}
    if W <= 0 or H <= 0:
        out["bad"].append("El borde no deja sitio en la plancha")
        return out
    if sum(r["count"] for r in rows if r["sketch"]) > MOST:
        out["bad"].append(f"Son más de {MOST} piezas: hazlo en varias veces")
        return out
    for g, rs in groups(rows).items():
        todo, areas = [], []
        for i, r in enumerate(rs):
            x0, y0, x1, y1 = GE.bbox(r["sketch"], False)
            a, b = x1 - x0, y1 - y0
            areas.append(area(r["sketch"]))
            lay = s["grain"] and b > a + EPS                                              # con veta, el largo de la pieza va con el de la plancha
            if lay:
                a, b = b, a
            fits = a <= W + EPS and b <= H + EPS or not s["grain"] and b <= W + EPS and a <= H + EPS
            if not fits:
                out["bad"].append(f"«{r['name']}» no cabe: mide {num(max(a, b))} × {num(min(a, b))} mm y en la plancha quedan {num(W)} × {num(H)}")
                continue
            todo += [((i, lay), a, b, not s["grain"])] * r["count"]
        best = None
        for order in ORDERS.values():
            got = _try(sorted(todo, key=lambda t: order((t[0], t[1], t[2]))), W, H, s["gap"])
            score = (len(got), max((x + w for _i, x, _y, _r, w, _h in got[-1]), default=0.0) if got else 0.0)
            if best is None or score < best[0]:
                best = (score, got)
        got = best[1]
        for n, on in enumerate(got, 1):
            net = [areas[i] for (i, _lay), *_ in on]
            out["sheets"].append({"group": g, "n": n, "of": len(got), "used": None if None in net else sum(net) / (s["size"][0] * s["size"][1]),
                                  "until": max(x + w for _i, x, _y, _r, w, _h in on) + s["margin"],
                                  "items": [{"row": rs[i], "x": x + s["margin"], "y": y + s["margin"], "turn": bool(r) != lay, "w": w, "h": h}
                                            for (i, lay), x, y, r, w, h in on]})
    return out


def drawing(sheet: dict) -> dict:
    """El croquis de una plancha entera, con el cero en su esquina."""
    from .laser_out import merge
    out, spun = M.new_sketch(), {}
    for it in sheet["items"]:
        k = (id(it["row"]), it["turn"])
        if k not in spun:
            sk = turned(it["row"]["sketch"]) if it["turn"] else it["row"]["sketch"]
            spun[k] = sk, GE.bbox(sk, False)
        sk, b = spun[k]
        merge(out, sk, it["x"] - b[0], it["y"] - b[1])
    return out


def say(p: dict) -> str:
    """«2 planchas: 78 % aprovechado; la última se llena hasta 640 mm»."""
    n = len(p["sheets"])
    if not n:
        return ""
    used = [q["used"] for q in p["sheets"]]
    t = "1 plancha" if n == 1 else f"{n} planchas"
    if None not in used:
        t += f": {math.floor(100 * sum(used) / n + .5)} % aprovechado"
    last = [q for q in p["sheets"] if q["n"] == q["of"]]
    if len(last) == 1:
        t += f"; {'se llena' if n == 1 else 'la última se llena'} hasta {num(round(last[0]['until']))} de {num(p['size'][0])} mm"
    return t
