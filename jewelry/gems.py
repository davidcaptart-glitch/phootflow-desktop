"""Las demás gemas de una joya, por grupos (sin Qt ni OCCT): dónde van, si caben y cuál es la más grande que cabe.

    {"id": "g1", "kind": "sides", "at": 4.9, "stone": {…}, "setting": {"type": "prongs" | "bezel", …}}      # una a cada lado de la central
    {"id": "g2", "kind": "row", "at": 8.1, "stone": {…}, "count": 4, "gap": 0.15}                            # en fila por el aro, con granos

`at` = mm por fuera del aro desde lo más alto hasta el eje de la (primera) gema: es lo que no cambia con la talla. Los grupos van a los dos lados, iguales;
con "side": "right" o "left", solo a uno.
Una hilera sin piedra central se centra arriba y `count` son todas (media alianza). Si no caben, no se cambia nada: se dice (`checks`), con la medida que sí
cabe (`most`) y dónde cabrían (`apart`). Las distancias se miden entre las piezas de verdad: garras, galerías y piedras, a la centésima.
"""
from __future__ import annotations

import copy
import functools
import json
import math

import numpy as np

from forms import doc as D

from . import heads as H
from . import stones as ST

SIDE = {"both": ("", "-"), "right": ("",), "left": ("-",)}      # el signo de su ángulo en cada lado
KINDS = {"sides": "Laterales", "row": "Hilera"}
ONE = {"sides": "lateral", "row": "hilera"}                    # su nombre delante de cada medida en FORMS
GAP = {"sides": 0.5, "row": 0.3}                               # mm libres hasta lo de al lado al ponerlas: un dibujo de partida, no un mínimo
ROW = {"w": 1.5, "count": 4, "gap": 0.15}
SIDES = {"w": 3.0}
SINK = 0.09                                                    # cuánto se hunde el filetín de una hilera en el aro, según su ancho
HOLD = 0.04                                                    # lo que monta cada grano sobre la piedra, según su ancho
MOST = 60                                                      # gemas de una hilera


def new(ring: dict, kind: str) -> dict:
    """Un grupo nuevo, puesto a continuación de lo que ya hay."""
    base = next((g["stone"] for g in reversed(ring.get("groups") or [])), None) or ring.get("stone") or {}
    stone = {"cut": "brilliant", "gem": base.get("gem", "diamond"), "w": (SIDES if kind == "sides" else ROW)["w"]}
    ids = {g["id"] for g in ring.get("groups") or []}
    gid = next(f"g{i}" for i in range(1, 99) if f"g{i}" not in ids)
    if kind == "sides":
        return {"id": gid, "kind": kind, "at": None, "stone": stone, "setting": {"type": "prongs", "count": 4}}
    return {"id": gid, "kind": kind, "at": None, "stone": stone, "count": ROW["count"] if ring.get("stone") else 7, "gap": ROW["gap"]}


def clean(items, ring: dict) -> list[dict]:
    """Los grupos completos sobre un anillo ya limpio. `ValueError` con lo que no vale."""
    if not isinstance(items or [], list):
        raise ValueError("Los grupos de gemas no se entienden")
    out, seen, outer = [], set(), ring["size"] / (2 * math.pi) + ring["band"]["thick"]
    for g in items or []:
        kind = g.get("kind") if isinstance(g, dict) else None
        if kind not in KINDS:
            raise ValueError(f"No conozco el grupo de gemas «{kind}»")
        gid = str(g.get("id") or f"g{len(out) + 1}")
        if gid in seen:
            raise ValueError("Dos grupos de gemas se llaman igual")
        seen.add(gid)
        if kind == "sides" and not ring["stone"]:
            raise ValueError("Las gemas laterales van a los lados de una central: ponla antes")
        s = ST.clean(g.get("stone") or {})
        if s["cut"] != "brilliant":
            raise ValueError("De momento, en laterales e hileras solo hay brillante redondo")
        at = g.get("at")
        if at is not None and (type(at) not in (int, float) or not 0 <= at <= math.pi * outer):
            raise ValueError("Ese sitio no está en el aro")
        side = g.get("side", "both")
        if side not in SIDE:
            raise ValueError(f"No conozco el lado «{side}»")
        one = {"id": gid, "kind": kind, "side": side, "at": at if at is None else float(at), "stone": s}
        if kind == "sides":
            st = g.get("setting") or {}
            if st.get("type", "prongs") not in ("prongs", "bezel"):
                raise ValueError(f"No conozco el engaste «{st.get('type')}»")
            one["setting"] = H.clean(st.get("type", "prongs"), st, s)
            if H.reach(s, one["setting"]) > 0.8 * outer:
                raise ValueError("La piedra es demasiado grande para este aro")
        else:
            n = g.get("count", ROW["count"])
            if type(n) is not int or not 1 <= n <= MOST:
                raise ValueError(f"Una hilera lleva de 1 a {MOST} gemas")
            if s["w"] > outer * 0.8:
                raise ValueError("La piedra es demasiado grande para este aro")
            one.update(count=n, gap=H.number(g, "gap", ROW["gap"]))
        out.append(one)
    for i, g in enumerate(out):
        if g["at"] is None:
            g["at"] = 0.0
            if g["kind"] != "row" or ring["stone"] or i:
                g["at"] = settle({**ring, "groups": out[:i + 1]}, g["id"], GAP[g["kind"]])
    return out


def group(ring: dict, gid: str) -> dict:
    return next(g for g in ring["groups"] if g["id"] == gid)


def middle(ring: dict, g: dict) -> bool:
    """¿Es una hilera centrada arriba, sin piedra central?"""
    return g["kind"] == "row" and g["at"] == 0 and g["side"] == "both"


def many(ring: dict, g: dict) -> int:
    """Cuántas gemas tiene el grupo en total."""
    return (1 if g["kind"] == "sides" else g["count"]) * (1 if middle(ring, g) else len(SIDE[g["side"]]))


def spaced(ring: dict, gid: str, gap: float) -> dict:
    """El grupo a `gap` mm de lo de antes; los de detrás se mueven con él."""
    return tidy(ring, gid, {**rooms(ring), gid: gap})


def split(ring: dict, gid: str) -> dict:
    """«Iguales a los dos lados» apagado: el grupo se parte en dos, uno por lado, que se cambian por separado."""
    out = copy.deepcopy(ring)
    g = group(out, gid)
    if g["side"] == "both":
        two = {**copy.deepcopy(g), "id": new(out, g["kind"])["id"], "side": "left"}
        g["side"] = "right"
        out["groups"].insert(out["groups"].index(g) + 1, two)
    return out


def join(ring: dict, gid: str) -> dict:
    """Y encendido: este manda en los dos lados y su pareja del otro se quita."""
    out = copy.deepcopy(ring)
    g = group(out, gid)
    other = next((x for x in out["groups"] if x["kind"] == g["kind"] and {x["side"], g["side"]} == {"left", "right"}), None)
    g["side"] = "both"
    out["groups"] = [x for x in out["groups"] if x is not other]
    return out


def total(ring: dict) -> int:
    return bool(ring["stone"]) + sum(many(ring, g) for g in ring["groups"]) + len(ring.get("extra") or ())


def stones(ring: dict) -> list[tuple[dict, int]]:
    """[(piedra, cuántas)], la central primero."""
    more: dict[str, list] = {}
    for g in ring.get("extra") or ():                          # las engastadas en FORMS, por tamaños
        more.setdefault(json.dumps(g["stone"], sort_keys=True), []).append(g["stone"])
    return ([(ring["stone"], 1)] if ring["stone"] else []) + [(g["stone"], many(ring, g)) for g in ring["groups"]] + [(x[0], len(x)) for x in more.values()]


def prefixes(ring: dict) -> dict[str, str]:
    """{id del grupo: el nombre que llevan sus medidas en FORMS}; "" = la piedra central."""
    out, used = {"": ""}, {}
    for g in ring["groups"]:
        k = ONE[g["kind"]]
        used[k] = used.get(k, 0) + 1
        out[g["id"]] = k if used[k] == 1 else f"{k}{used[k]}"
    return out


def label(ring: dict, gid: str) -> str:
    """«Central», «Laterales», «Hilera», «Hilera 2»."""
    if not gid:
        return "Central"
    g = group(ring, gid)
    same = [x["id"] for x in ring["groups"] if x["kind"] == g["kind"]]
    return KINDS[g["kind"]] + (f" {same.index(gid) + 1}" if len(same) > 1 else "")


def carats(ring: dict) -> float | None:
    """Los quilates calculados de todas; None si de alguna no se sabe lo que pesa."""
    out = [(ST.carats(s), n) for s, n in stones(ring)]
    return sum(n * sum(c) / 2 for c, n in out) if out and all(c for c, _n in out) else None


# ---------------------------------------------------------------------------------------------- medidas y receta
def measures(params: dict, ring: dict, cast: dict | None, sink: float) -> None:
    pre = prefixes(ring)
    for g in ring["groups"]:
        n = H.Names(params, pre[g["id"]])
        n.put({"sitio": g["at"], "angulo": "sitio/(radio+grueso)*180/pi"})
        if g["kind"] == "sides":
            H.measures(n, g["stone"], g["setting"], cast, sink)
            continue
        s = g["stone"]
        n.put({"piedra": s["w"], "tabla": f"{s['table']!r}*piedra", "corona": f"{s['crown']!r}*piedra", "culata": f"{s['pavilion']!r}*piedra", "filetin": f"{s['girdle']!r}*piedra",
               "cuantas": g["count"], "hueco": g["gap"], "hondo": f"{SINK}*piedra", "alto": "radio+grueso-hondo", "paso": "(piedra+hueco)/alto*180/pi",
               "grano": f"max(0.12*piedra, hueco/2+{HOLD}*piedra+0.02)", "lado": f"sqrt(max((piedra/2+grano-{HOLD}*piedra)**2-((piedra+hueco)/2)**2, (0.6*grano)**2))"})
        if cast:
            n.put({"de_mas": cast["extra"]})


def _first(ring: dict, g: dict) -> tuple[str, str, bool]:
    """(signo de su lado, ángulo de la primera, ¿se repite al otro lado?)"""
    if middle(ring, g):
        return "", "(-(cuantas-1)/2*paso)", False
    s = SIDE[g["side"]]
    return s[0], s[0] + "angulo", len(s) > 1


def _around(part: dict, n: H.Names, of: list[str], count: str, s: str, two: bool, name: str) -> None:
    """Lo repite por el aro y, si va a los dos lados, al otro. `s` = el signo de su lado."""
    done = list(of)
    if _count(part, n, count) > 1:
        done.append(D.add(part, "circular", of=of, axis="Y", count=n(count), angle=n(f"{s}paso*({count}-1)"), name=f"{name}: todas"))
    if two:
        D.add(part, "mirror", of=done, plane="YZ", name=f"{name}: al otro lado")


def _count(part: dict, n: H.Names, e: str) -> int:
    from forms import params as PA
    return round(PA.number(n(e), D.values(part)))


def heads(part: dict, vals: dict, ring: dict, cast: dict | None, band: str) -> None:
    """Los engastes de los grupos, unidos al aro: garras o chatón a los lados; en una hilera, sus huecos abiertos y sus granos."""
    pre = prefixes(ring)
    for g in ring["groups"]:
        n, name = H.Names(part["params"], pre[g["id"]]), label(ring, g["id"])
        if g["kind"] == "sides":
            for s in SIDE[g["side"]]:
                side = "al otro" if s else "a un lado"
                hid = H.head(part, vals, n, g["setting"], bool(cast), f"{name} {side}")
                D.add(part, "rotate", turns=[{"axis": "Y", "angle": s + n("angulo")}], about=[0, 0, 0], body=hid, name=f"{name}: a su sitio")
                D.add(part, "combine", op="union", target=band, tools=[hid], name=f"{name}: unir")
            continue
        s0, at, two = _first(ring, g)
        if not cast or cast["seat"] == "cut":                  # el hueco se abre antes de los granos, que quedan de pie dentro de él
            _around(part, n, [H.seat(part, vals, n, "open", "", f"{name}: huecos", at)], "cuantas", s0, two, f"{name}: huecos")
        # entre dos gemas, y en cada punta, un par de granos que sujetan las dos
        beads = []
        for s in ("", "-"):
            dr = H.Draw(vals, n, f"({at}{'+' if s0 else '-'}paso/2)")
            r, lo, hi = "(grano+pulido)", "(alto-grano)", "(alto+filetin/2+0.5*grano" + ("+de_mas)" if cast else ")")
            a, b, c, d = dr.pt("0", f"{lo}-{r}"), dr.pt(r, lo), dr.pt(r, hi), dr.pt("0", f"{hi}+{r}")
            from sketch2d import model as SK
            SK.add_arc(dr.sk, dr.pt("0", lo, construction=True), a, b)
            SK.add_line(dr.sk, b, c)
            SK.add_arc(dr.sk, dr.pt("0", hi, construction=True), c, d)
            beads.append(H.revolve(part, f"{name}: granos", "XZ", dr, SK.add_line(dr.sk, d, a), offset=n(f"{s}lado"), op="add"))
        _around(part, n, beads, "(cuantas+1)", s0, two, f"{name}: granos")


def seats(part: dict, vals: dict, ring: dict, cast: dict | None) -> None:
    """El sitio de cada gema, al final: ni el engaste de al lado puede ocuparlo."""
    pre, how = prefixes(ring), cast["seat"] if cast else ""
    for g in ring["groups"]:
        n, name = H.Names(part["params"], pre[g["id"]]), label(ring, g["id"])
        if g["kind"] == "sides":
            for s in SIDE[g["side"]]:
                H.seat(part, vals, n, g["setting"]["type"], how, f"{name}: asiento {'al otro' if s else 'a un lado'}", s + "angulo")
        else:                                                  # en la terminada, el hueco justo de la piedra; en la fundida, abierto para que entre
            kind = "open" if cast else "row"
            s0, at, two = _first(ring, g)
            _around(part, n, [H.seat(part, vals, n, kind, how, f"{name}: asientos", at)], "cuantas", s0, two, f"{name}: asientos")


# ---------------------------------------------------------------------------------------------- dónde está cada una
def turn(deg: float) -> np.ndarray:
    """Las filas son los ejes nuevos: `puntos @ turn(a)` los lleva al ángulo `a` del aro."""
    a = math.radians(deg)
    return np.array([[math.cos(a), 0, -math.sin(a)], [0, 1.0, 0], [math.sin(a), 0, math.cos(a)]])


def spread(ring: dict, g: dict, v: dict) -> list[float]:
    """Los ángulos de las gemas de un grupo, de un lado al otro. `v` = sus medidas (`Names.local`)."""
    if middle(ring, g):
        return [(i - (g["count"] - 1) / 2) * v["paso"] for i in range(g["count"])]
    out = [v["angulo"]] if g["kind"] == "sides" else [v["angulo"] + i * v["paso"] for i in range(g["count"])]
    return sorted(-a if s else a for s in SIDE[g["side"]] for a in out)


def placed(ring: dict, vals: dict) -> list[dict]:
    """Cada gema de la joya: {"id" ("" = la central), "stone", "setting", "angle", "z" = alto del centro del filetín, "v" = sus medidas}."""
    pre = prefixes(ring)
    out = [{"id": "", "stone": ring["stone"], "setting": ring["setting"], "angle": 0.0, "z": vals["alto"], "v": vals}] if ring["stone"] else []
    for g in ring["groups"]:
        v = H.Names({}, pre[g["id"]]).local(vals)
        out += [{"id": g["id"], "stone": g["stone"], "setting": g.get("setting") or {"type": "beads"}, "angle": a, "z": v["alto"], "v": v} for a in spread(ring, g, v)]
    return out


@functools.lru_cache(256)
def _balls(key: str) -> np.ndarray:
    """El engaste y su piedra hechos bolas [x, y, z, radio], de pie sobre su eje: lo que hay entre dos se mide restando."""
    stone, st, v = json.loads(key)
    h, w, out = ST.heights(stone), stone["w"] / 2, []
    t = np.linspace(0, 2 * math.pi, 72, endpoint=False)

    def loop(r, z, ball=0.0):
        out.append(np.stack([r * np.cos(t), r * np.sin(t), np.full(72, v["alto"] + z if ball == 0 else z), np.full(72, ball)], axis=1))
    loop(1e-9, 0)
    for f in np.linspace(0, 1, 6):
        loop(w * (1 - f) + 1e-9, -h["edge"] + f * (h["culet"] + h["edge"]))
        loop(w + f * (stone["table"] * w - w), h["edge"] + f * (h["top"] - h["edge"]))
    if st["type"] == "prongs":
        from . import quick as Q
        pts, rad = Q._axes(v, None)
        for k in range(st["count"]):
            a = 2 * math.pi * k / st["count"] + math.radians(v["giro"])
            for i, (p, q) in enumerate(zip(pts, pts[1:])):
                f = np.linspace(0, 1, max(2, math.ceil(math.dist(p, q) / 0.12)))
                x, z = p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])
                out.append(np.stack([x * math.cos(a), x * math.sin(a), z, np.full(len(f), rad if i == 0 else 0.95 * rad)], axis=1))
        for x, z in Q._rail_at(v):
            loop(x, z, v["galeria"] / 2)
    elif st["type"] == "bezel":
        for z in np.linspace(v["base"], v["borde"], max(2, math.ceil((v["borde"] - v["base"]) / 0.2))):
            loop(w + v["pared"], z - v["alto"])
    return np.concatenate(out)


def _ball(p: dict, side: int) -> np.ndarray:
    """Solo la mitad que mira a la vecina y un lado del aro: el otro es igual."""
    keep = ("alto", "base", "borde", "pared", "galeria", "garra", "garras", "giro", "inclina", "codo_x", "codo_z", "pie_x", "punta", "bisel", "corona", "piedra", "tabla", "filetin", "pulido")
    b = _balls(json.dumps([p["stone"], p["setting"], {k: p["v"][k] for k in keep if k in p["v"]}], sort_keys=True))
    return b[(b[:, 0] * side > -0.05) & (b[:, 1] > -0.05)]


def _above(b: np.ndarray, angle: float, inside: float) -> np.ndarray:
    b = b[np.hypot(b[:, 0], b[:, 2]) + b[:, 3] > inside]
    return np.concatenate([b[:, :3] @ turn(angle), b[:, 3:]], axis=1)


def between(p: dict, q: dict, inside: float) -> float:
    """mm libres entre dos gemas con sus engastes (`q`, la siguiente), por encima del aro (`inside` = su radio de fuera); negativo si se montan. Dentro del aro ya
    es todo metal, salvo si una va hundida en él: entonces cuenta también por donde asoma."""
    if "beads" in (p["setting"]["type"], q["setting"]["type"]):
        inside -= 0.35 * min(p["stone"]["w"], q["stone"]["w"])
    a, b = _above(_ball(p, 1), p["angle"], inside), _above(_ball(q, -1), q["angle"], inside)
    if not len(a) or not len(b):
        return math.inf
    d = np.sqrt(((a[:, None, :3] - b[None, :, :3]) ** 2).sum(axis=2)) - a[:, None, 3] - b[None, :, 3]
    return min(float(d.min()), -_inside(a, q), -_inside(b, p))


def _inside(balls: np.ndarray, p: dict) -> float:
    """Cuánto se meten esas bolas en la piedra de `p` (negativo si no llegan)."""
    h, w = ST.heights(p["stone"]), p["stone"]["w"] / 2
    c = balls[:, :3] @ turn(p["angle"]).T
    edge = np.interp(c[:, 2] - p["z"], [h["culet"], -h["edge"], h["edge"], h["top"]], [0, w, w, p["stone"]["table"] * w], left=-9, right=-9)
    deep = edge - np.hypot(c[:, 0], c[:, 1])
    return float(np.where(deep > 1e-6, deep, -math.inf).max())


def gaps(ring: dict, vals: dict) -> list[dict]:
    """Lo que hay entre cada gema y la siguiente, dando la vuelta: [{"a", "b" (grupos), "gap", "angle" (dónde)}], la más justa de cada pareja de grupos."""
    items, inside, best = sorted(({**p, "angle": p["angle"] % 360} for p in placed(ring, vals)), key=lambda p: p["angle"]), vals["radio"] + vals["grueso"], {}
    n, seen = len(items), {}
    for i in range(n if n > 2 else n - 1):
        p, q = items[i], items[(i + 1) % n]
        step = (q["angle"] - p["angle"]) % 360
        if step > 180:                                         # por ese lado no son vecinas
            continue
        k = (*sorted((p["id"], q["id"])), round(step, 5))
        if k not in seen:                                      # la misma pareja a la misma distancia ya se ha medido
            seen[k] = between(p, q, inside)
        key, at = k[:2], p["angle"] + step / 2
        if key not in best or seen[k] < best[key]["gap"] - 1e-9 or (abs(seen[k] - best[key]["gap"]) < 1e-9 and at % 360 < 180 <= best[key]["angle"] % 360):
            best[key] = {"a": p["id"], "b": q["id"], "gap": seen[k], "angle": at}
    return list(best.values())


def room(ring: dict, gid: str) -> float:
    """mm libres entre un grupo y lo de al lado hacia la piedra central (o, si no hay, consigo mismo)."""
    from . import rings as R
    mine = SIDE[group(ring, gid)["side"]]
    order = [""] * bool(ring["stone"]) + [g["id"] for g in sorted(ring["groups"], key=lambda g: g["at"]) if set(mine) & set(SIDE[g["side"]])]
    i = order.index(gid)
    near = {gid, order[i - 1] if i else gid}
    return min((x["gap"] for x in gaps(ring, R.values(ring)) if {x["a"], x["b"]} == near), default=math.inf)


# ---------------------------------------------------------------------------------------------- hacer sitio
def _at(ring: dict, gid: str, at: float) -> dict:
    r = copy.deepcopy(ring)
    group(r, gid)["at"] = at
    return r


def settle(ring: dict, gid: str, gap: float) -> float:
    """El sitio en que ese grupo queda a `gap` mm de lo de antes, hacia fuera. El último sitio del aro si no llega a caber."""
    from . import rings as R
    g = group(ring, gid)
    if g["kind"] == "row" and not ring["stone"] and all(x["id"] == gid or x["at"] > 0 for x in ring["groups"]):
        return 0.0
    v = R.values(_at(ring, gid, 0.0))
    inside, pre = v["radio"] + v["grueso"], prefixes(ring)
    ids = [x["id"] for x in ring["groups"]]
    near = {"", *(x["id"] for x in ring["groups"][:ids.index(gid)] if set(SIDE[x["side"]]) & set(SIDE[g["side"]]))}
    left = SIDE[g["side"]][0] == "-"                           # el otro lado es igual visto en un espejo
    mine = H.Names({}, pre[gid]).local(v)
    me = {"id": gid, "stone": g["stone"], "setting": g.get("setting") or {"type": "beads"}, "z": mine["alto"], "v": mine}
    before = max(({**p, "angle": -p["angle"] if left else p["angle"]} for p in placed(ring, v) if p["id"] in near), key=lambda p: p["angle"], default=None)
    if before is None:
        return 0.0
    lo, hi, mm = before["angle"], 180.0, math.radians(1) * inside           # mm por grado
    mid = lo + (H.reach(before["stone"], before["setting"]) + H.reach(g["stone"], me["setting"]) + gap) / mm
    for _ in range(26):
        d = between(before, {**me, "angle": mid}, inside) if lo < mid < hi else math.nan
        if abs(d - gap) < 2e-4:                                # casi siempre en cuatro pasos: lo que falta es lo que hay que moverla
            return round(mid * mm, 3)
        if d < gap:
            lo = max(lo, mid)
        elif d < math.inf:
            hi = min(hi, mid)
        mid += (gap - d) / mm if math.isfinite(d) else math.nan
        if not lo < mid < hi:
            break
    for _ in range(20):                                        # y si no, partiendo por la mitad
        mid = (lo + hi) / 2
        if between(before, {**me, "angle": mid}, inside) >= gap:
            hi = mid
        else:
            lo = mid
    return round(math.radians(hi) * inside, 3)


def tidy(ring: dict, first: str = "", keep: dict | None = None) -> dict:
    """El mismo anillo con los grupos recolocados desde `first` hacia fuera, cada uno a la distancia de `keep` ({grupo: mm}) o a la de partida."""
    out = {**copy.deepcopy(ring), "groups": []}
    go = not first
    for g in copy.deepcopy(ring["groups"]):
        go = go or g["id"] == first
        out["groups"].append(g)
        if go and not (g["kind"] == "row" and not ring["stone"] and len(out["groups"]) == 1):
            g["at"] = settle(out, g["id"], (keep or {}).get(g["id"], GAP[g["kind"]]))
    return out


def rooms(ring: dict) -> dict[str, float]:
    """{grupo: mm libres hasta lo de antes}: lo que hay que conservar al cambiar de talla."""
    return {g["id"]: d for g in ring["groups"] if math.isfinite(d := room(ring, g["id"]))}


def apart(ring: dict, gid: str) -> dict:
    """El grupo, y los que vienen detrás, separados lo justo para que no se toquen."""
    now = rooms(ring)
    return tidy(ring, gid, {k: v if k != gid and v >= 0.05 else GAP[group(ring, k)["kind"]] for k, v in now.items()})


def touching(ring: dict) -> list[dict]:
    from . import rings as R
    return [x for x in gaps(ring, R.values(ring)) if x["gap"] < 0]


def most(ring: dict, gid: str, hi: float = 0.0) -> float | None:
    """La gema más grande de ese grupo, a la décima, que cabe sin mover nada. None si no cabe ninguna."""
    from . import rings as R
    r = copy.deepcopy(ring)
    s = group(r, gid)["stone"] if gid else r["stone"]
    others = {(x["a"], x["b"]) for x in touching(ring) if gid not in (x["a"], x["b"])}

    def ok(w: float) -> bool:
        s.update(w=w, l=w)
        try:
            c = R.clean(r)
        except ValueError:
            return False
        return all((x["a"], x["b"]) in others for x in touching(c)) and (not gid or group(c, gid)["kind"] != "row" or w < c["band"]["width"])
    up = round((hi or (6.0 if gid else 12.0)) * 10)
    lo = next((k for k in (40, 30, 20, 15, 12, 10, 8, 6) if k < up and ok(k / 10)), None)
    if lo is None:
        return None
    while up - lo > 1:
        mid = (lo + up) // 2
        lo, up = (mid, up) if ok(mid / 10) else (lo, mid)
    return lo / 10
