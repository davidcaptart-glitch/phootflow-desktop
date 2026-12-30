"""Piezas para láser (D-300), sin Qt ni OCCT: de qué plancha sale una pieza y qué corta el láser. La pieza de FORMS no cambia.

    o = look(engine, plan, body, n)            # lo que se ve por esa dirección (`occt_laser`), exacto
    p = propose(o, own, shop, hole)            # la propuesta: acabada o en bruto, plancha, creces y qué se hace con cada agujero
    r = cut(engine, plan, body, o, p)          # el contorno en mm (`sketch2d`, capas CORTE y MARCAS), comprobado contra el sólido

`own` = lo que ha elegido el usuario para esa pieza (`part["laser"][cuerpo]`, `clean`): n, edges all|none|some, off, edge, face, plate, how y
do {clave: opción}. `shop` = lo que tiene su taller (`shops.Shops.laser`): sin cifras no se descarta nada, y se dice. `hole(t)` = el agujero más
pequeño para ese grueso y si es del taller. Todo son propuestas; un bruto por el que asoma la pieza no se puede cortar.
"""
from __future__ import annotations

import json
import math
import re

from sketch2d import model as M

from . import sheet as S
from .sheet import num

EDGE, FACE = 3.0, 1.0                             # creces de partida, en mm: las decide el taller
SAME = 1e-3                                       # mm
CROSS = 2.5                                       # medio brazo de una marca
MARKS = "MARCAS"
EDGES = ("all", "some", "none")
DO = ("cut", "less", "mark", "none")
NAMES = {"top": "Por arriba", "front": "De frente", "side": "De lado", "face": "Por su cara"}


def clean(d) -> dict:
    """Lo elegido por el usuario, sin nada que no valga."""
    d, out = d if isinstance(d, dict) else {}, {}

    def ok(v, lo, hi):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi
    n = d.get("n")
    if isinstance(n, (list, tuple)) and len(n) == 3 and all(ok(x, -1.0001, 1.0001) for x in n) and math.hypot(*n) > 0.5:
        out["n"] = [float(x) for x in n]
    if d.get("edges") in EDGES:
        out["edges"] = d["edges"]
    if isinstance(d.get("off"), list):
        out["off"] = [[float(x) for x in p] for p in d["off"][:2000] if isinstance(p, (list, tuple)) and len(p) == 2 and all(ok(x, -1e6, 1e6) for x in p)]
    for k, top in (("edge", 50), ("face", 50)):
        if ok(d.get(k), 0, top):
            out[k] = float(d[k])
    if ok(d.get("plate"), 1e-3, 500):
        out["plate"] = float(d["plate"])
    if d.get("how") in ("raw", "flat"):
        out["how"] = d["how"]
    if isinstance(d.get("do"), dict):
        out["do"] = {str(k)[:80]: v for k, v in list(d["do"].items())[:500] if v in DO}
    return out


def _ask(engine, op: str, data: dict, seconds: float, progress=None, cancel=None) -> dict:
    from .engine import EngineError
    try:
        return engine.call(op, data, seconds, progress, cancel)
    except EngineError as e:
        if e.code != "failed":
            raise
        raise ValueError(e.detail.removeprefix("ValueError: ")) from None


def look(engine, plan: dict, body: str = "", n=None, progress=None, cancel=None) -> dict:
    return _ask(engine, "laser_outline", {**plan, "body": body, **({"n": list(n)} if n else {})}, 120, progress, cancel)


# ---------------------------------------------------------------------------------------------- lo que hay que decidir
def _near(a, b, tol: float = 1e-3) -> bool:
    return math.dist(a, b) < tol


def _many(k: int, one: str, more: str) -> str:
    return one if k == 1 else f"{k} {more}"


def _of_hole(o: dict, level: dict) -> bool:
    """El fondo de un agujero o de su caja: no es un rebaje aparte."""
    return any(_near(h["c"], level["c"], 0.01) and all(abs(2 * h["r"] - s) < 0.01 for s in level["size"]) for h in o["holes"])


def _things(o: dict, raw: bool, edge: float, least: float, t: float, do: dict) -> list[dict]:
    """Los agujeros y rebajes, juntos los iguales, cada uno con lo que se puede hacer con él y lo que se propone."""
    rows: dict[str, dict] = {}
    rounds = []

    def add(key, one, more, say, opts, best, spot, **kw):
        r = rows.setdefault(key, {"key": key, "names": (one, more), "say": say, "options": opts, "best": best, "spots": [], **kw})
        r["spots"].append(spot)

    for i, v in enumerate(o["voids"]):
        if len(v) != 1 or v[0]["type"] != "circle":
            xs, ys = zip(*(p for e in v for p in _ends(e)))
            a, b = sorted((max(xs) - min(xs), max(ys) - min(ys)), reverse=True)
            w = f"{num(a)} × {num(b)}"
            add(f"slot:{w}", f"Hueco de {w}", f"huecos de {w}", "Atraviesa: el láser lo corta tal cual", [("cut", "Cortar"), ("none", "No hacerlo")], "cut",
                {"void": i, "c": [(max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2]})
            continue
        c, r = v[0]["c"], v[0]["r"]
        rounds.append(c)
        d = 2 * r
        small = d < least - SAME
        th = next((m for m in o["threads"] if m["along"] and _near(m["c"], c)), None)
        sunk = any(_near(x["c"], c) for x in o["cones"])
        box = [x for x in o["holes"] if _near(x["c"], c) and x["r"] > r + SAME]
        why = f"Ø {num(d)} es menos que el Ø {num(least)} del taller en {num(t)} mm"
        spot = {"void": i, "c": c, "r": r}
        no = "none" if raw else "mark"
        if th:
            opts = [("cut", f"Taladro Ø {num(d)}"), ("mark", "Marca"), ("none", "No hacerlo")]
            add(f"thread:{th['label']}:{num(d, 3)}", f"Rosca {th['label']}", f"roscas {th['label']}", why if small else "El láser corta el taladro; la rosca se hace después",
                opts, no if small else "cut", spot, small=small)
        elif sunk or box:
            what = ("Avellanado", "avellanados") if sunk else ("Agujero con caja", "agujeros con caja")
            opts = [("cut", f"Pasante Ø {num(d)}"), ("mark", "Marca"), ("none", "No hacerlo")]
            add(f"{'sink' if sunk else 'bore'}:{num(d, 3)}", f"{what[0]} Ø {num(d)}", f"{what[1]} Ø {num(d)}",
                why if small else f"El láser corta el agujero; {'el cono' if sunk else 'la caja'} se hace después", opts, no if small else "cut", spot, small=small)
        else:
            less = d - edge
            opts = [("cut", f"Cortar a Ø {num(d)}")] + ([("less", f"Dejar en Ø {num(less)}")] if edge > 0 and less > max(least, 0) - SAME and less > 0 else []) + [("mark", "Marca"), ("none", "No hacerlo")]
            add(f"hole:{num(d, 3)}", f"Agujero Ø {num(d)}", f"agujeros Ø {num(d)}", why if small else "Queda a su medida. Si lleva ajuste, déjalo más pequeño" if len(opts) > 3
                else "Queda a su medida", opts, no if small else "cut", spot, small=small)
    blind = {}
    for x in o["holes"]:                                                                # los que no atraviesan: de cada eje, el más estrecho
        if any(_near(x["c"], c) for c in rounds) or x["turn"] < 2 * math.pi - 1e-3:
            continue
        k = (round(x["c"][0], 3), round(x["c"][1], 3))
        if k not in blind or x["r"] < blind[k]["r"]:
            blind[k] = x
    for x in blind.values():
        th = next((m for m in o["threads"] if m["along"] and _near(m["c"], x["c"])), None)
        d, name = num(2 * x["r"]), ("Rosca ciega " + th["label"], "roscas ciegas " + th["label"]) if th else (f"Agujero ciego Ø {num(2 * x['r'])}", f"agujeros ciegos Ø {num(2 * x['r'])}")
        add(f"blind:{th['label'] if th else d}", *name, "No atraviesa: se taladra después", [("mark", "Marca"), ("none", "No hacerlo")], "none" if raw else "mark", {"c": x["c"], "r": x["r"]})
    lo, hi = o["lo"], o["hi"]
    for x in o["levels"]:
        if _of_hole(o, x):
            continue
        (x0, y0), (x1, y1) = x["box"]
        inner = x0 > lo[0] + SAME and y0 > lo[1] + SAME and x1 < hi[0] - SAME and y1 < hi[1] - SAME
        name = ("Rebaje", "rebajes") if inner else ("Escalón", "escalones")
        z = num(x["depth"])
        add(f"level:{inner}:{z}", f"{name[0]} de {z} mm", f"{name[1]} de {z} mm", "No atraviesa: se fresa después", [("none", "No se corta"), ("mark", "Marca")], "none", {"c": x["c"]})
    out = []
    for r in rows.values():
        k = len(r["spots"])
        r["name"] = _many(k, *r.pop("names"))
        r["options"] = [{"id": i, "text": t.replace("hacerlo", "hacer" + ("la" if "rosca" in r["name"].lower() else "lo") + ("s" if k > 1 else ""))} for i, t in r["options"]]
        have = [x["id"] for x in r["options"]]
        r["do"] = do.get(r["key"]) if do.get(r["key"]) in have else r["best"]
        out.append(r)
    return out


def _ends(e: dict) -> list:
    if e["type"] == "line":
        return [e["a"], e["b"]]
    if e["type"] == "bspline":
        return e["poles"]
    c, r = e["c"], e["r"]
    if e["type"] == "circle":
        return [[c[0] - r, c[1] - r], [c[0] + r, c[1] + r]]
    return [[c[0] + r * math.cos(e["a0"] + e["sweep"] * k / 16), c[1] + r * math.sin(e["a0"] + e["sweep"] * k / 16)] for k in range(17)]


def plain(o: dict) -> bool:
    """¿Sale acabada (salvo roscas, conos y cajas de sus agujeros)? Recta de arriba abajo, sin rebajes ni cantos que mecanizar."""
    return not o["other"] and not o["side"] and o["exact"] and all(_of_hole(o, x) for x in o["levels"])


def grow(o: dict, how: str, off: list, mm: float) -> list[float]:
    """Las creces de cada arista del contorno. Un arco entre dos cantos rectos solo crece si crecen los dos: así no asoma en el que se queda como está."""
    es = o["edges"]
    if how == "none" or mm <= 0:
        return [0.0] * len(es)
    skip = [how == "some" and any(_near(p, e["mid"], 0.01) for p in off) for e in es]
    n = len(es)
    for i, e in enumerate(es):
        if n > 2 and e["e"]["type"] == "arc" and es[i - 1]["e"]["type"] == "line" == es[(i + 1) % n]["e"]["type"]:
            skip[i] = skip[i - 1] or skip[(i + 1) % n]
    return [0.0 if s else mm for s in skip]


def propose(o: dict, own: dict | None = None, shop: dict | None = None, hole=None) -> dict:
    """La propuesta entera. `stop` = así no se puede cortar; `notes` = lo que hay que saber."""
    own, shop = clean(own), shop or {"plates": [], "max": None, "edge": None, "face": None}
    here = max(range(len(o["dirs"])), key=lambda i: abs(sum(a * b for a, b in zip(o["dirs"][i]["n"], o["n"]))))
    h = o["hi"][2] - o["lo"][2]
    plates = shop["plates"]
    notes, stop = [], ""
    edge = own.get("edge", shop["edge"] if shop["edge"] is not None else EDGE)
    face = own.get("face", shop["face"] if shop["face"] is not None else FACE)
    stock = next((p for p in plates if abs(p - h) <= 0.005), None)
    flat = own["how"] == "flat" if "how" in own else plain(o) and (stock is not None or not plates)
    if flat:
        need, plate = h, own.get("plate", stock or h)
        edges = own.get("edges", "none")
    else:
        need = h + 2 * face
        plate = own.get("plate", next((p for p in plates if p >= need - SAME), None if plates else need))
        edges = own.get("edges", "all")
    if plate is None:
        notes.append({"code": "thick", "text": f"Hacen falta {num(need)} mm y tu plancha más gruesa es de {num(plates[-1])}"})
        plate = need
    elif not plates:
        notes.append({"code": "no_plates", "text": "No has escrito qué planchas tiene tu taller: el grueso es el que hace falta, no uno que exista seguro"})
    if plate < h - SAME:
        stop = f"La pieza se sale del bruto: asoma {num((h - plate) / 2)} mm por cada cara"
        notes.append({"code": "out", "text": stop, "mm": (h - plate) / 2})
    elif plate < need - SAME:
        notes.append({"code": "tight", "text": f"Quedan {num((plate - h) / 2)} mm en cada cara, menos que los {num(face)} que pides"})
    if shop["max"] and plate > shop["max"] + SAME:
        notes.append({"code": "max", "text": f"Hacen falta {num(plate)} mm y tu taller corta {num(shop['max'])}. El bruto se puede sacar para otra máquina", "mm": plate - shop["max"]})
    turned = o.get("turned")
    if turned and turned["long"] > turned["d"]:
        notes.append({"code": "bar", "text": f"Es redonda: sale mejor de una barra de Ø {num(turned['d'])}"})
    if not o["exact"]:
        notes.append({"code": "rough", "text": "Tiene superficies libres: el contorno es un rectángulo que la contiene, no su silueta"})
    least, mine = hole(plate) if hole else (0.0, True)
    if not mine and least:
        notes.append({"code": "hole_guess", "text": f"Agujero más pequeño: Ø {num(least)} en {num(plate)} mm. Es una cifra orientativa: la buena te la da tu taller"})
    things = _things(o, not flat, edge, least, plate, own.get("do") or {})
    if o["side"]:
        notes.append({"code": "side", "text": _many(len(o["side"]), "Un agujero de lado: se hace después", "agujeros de lado: se hacen después")})
    if o["other"] or not flat:
        notes.append({"code": "after", "text": "Los cantos redondeados y las caras se acaban después, con las creces."})
    return {"flat": flat, "dir": o["dirs"][here]["id"], "dirs": [{**d, "name": NAMES[d["id"]], "need": d["h"] if flat else d["h"] + 2 * face, "best": d["id"] == o["best"],
                                                                  "fits": not shop["max"] or (d["h"] if flat else d["h"] + 2 * face) <= shop["max"] + SAME} for d in o["dirs"]],
            "h": h, "need": need, "plate": plate, "edge": edge, "face": face, "edges": edges, "grow": grow(o, edges, own.get("off") or [], edge), "things": things, "least": least,
            "notes": notes, "stop": stop}


# ---------------------------------------------------------------------------------------------- cortar
def cut(engine, plan: dict, body: str, o: dict, p: dict, density: float | None = None, progress=None, cancel=None) -> dict:
    """{sketch, size, volume, out, ok, why, weight, piece_weight, marks}. `ValueError` si el motor no puede."""
    keep, bore, marks = [], [], []
    for t in p["things"]:
        for s in t["spots"]:
            if t["do"] == "cut":
                keep.append(s["void"])
            elif t["do"] == "less":
                bore.append([*s["c"], s["r"] - p["edge"] / 2])
            elif t["do"] == "mark":
                marks.append(s["c"])
    mid = (o["lo"][2] + o["hi"][2]) / 2
    r = _ask(engine, "laser_blank", {**plan, "body": body, "n": o["n"], "grow": p["grow"], "keep": keep, "bore": bore, "z": [mid - p["plate"] / 2, mid + p["plate"] / 2]}, 120, progress, cancel)
    dx, dy = -r["at"][0], -r["at"][1]
    ents = [_shift(e, dx, dy) for lp in r["loops"] for e in lp]
    sk = S._sketch(ents)
    for x, y in marks:
        x, y = x + dx, y + dy
        for a, b in (((x - CROSS, y), (x + CROSS, y)), ((x, y - CROSS), (x, y + CROSS))):
            M.add_line(sk, a, b, layer=MARKS)
    out = r["out"] > r["tol"]
    why = p["stop"] or ("La pieza se sale del bruto" if out else "")
    kg = None if density is None else r["volume"] * density * 1e-9
    own = None if density is None else o["volume"] * density * 1e-9
    return {"sketch": sk, "size": r["size"], "volume": r["volume"], "out": r["out"], "ok": not why, "why": why, "weight": kg, "piece_weight": own, "marks": len(marks), "origin": r["at"], "exact": r["exact"]}


def _shift(e: dict, dx: float, dy: float) -> dict:
    out = dict(e)
    for k in ("a", "b", "c"):
        if k in e:
            out[k] = [e[k][0] + dx, e[k][1] + dy]
    if "poles" in e:
        out["poles"] = [[x + dx, y + dy] for x, y in e["poles"]]
    return out


def least(shops, sid: str, material: str):
    """`hole` para `propose`: el agujero más pequeño que corta ese taller en ese grueso; sin su cifra, la orientativa de siempre (`sheet_check`)."""
    from . import sheet_check as C

    def at(t: float) -> tuple[float, bool]:
        own = ((shops.look(sid, material, t) if shops and sid else None) or {}).get("mins", {}).get("hole")
        return (own, True) if own is not None else (C.minimums(t)["hole"], False)
    return at


# ---------------------------------------------------------------------------------------------- listas
def targets(doc: dict, folder: str = "") -> list[dict]:
    """Lo que hay en una pieza, en una soldada o en un ensamblaje: [{key, name, count, plan, body, material, part, own}]. Los tubos llevan `no`."""
    from . import doc as D
    from . import kinds as K
    from . import mass as MA

    def inside(part, params, files, mix, key, name, count, own):
        if part.get("weld"):
            from . import weld as WE
            names, tubes = WE.names(part["weld"]), {m["id"] for m in part["weld"]["members"]}
            bodies = [(b, names.get(b, b), b in tubes) for b in WE.bodies(part["weld"])]
        else:
            bodies = [("", name, False)]
        own = own or {}
        for b, n, tube in bodies:
            if D.skins(part):
                tube = D.OPEN
            row = {"key": f"{key}/{b}", "name": n, "count": count, "body": b, "material": MA.body_material(mix, b), "own": own.get(b) or {}, "part": key}
            yield {**row, "no": tube if isinstance(tube, str) else "Son tubo: van en la lista de corte"} if tube else {**row, "plan": D.plan(part, common=params, files=files)}
    if K.of(doc) != "assembly":
        p = D.first(doc)
        return list(inside(p, doc["params"], folder, p, "", doc["name"], 1, p.get("laser")))
    from . import assembly as A
    out = []
    for p in doc["parts"]:
        k = sum(c["part"] == p["id"] for c in doc["copies"])
        if not k:
            continue
        try:
            r = A.recipe(doc, folder, p["id"])
        except (ValueError, OSError) as e:
            out.append({"key": p["id"] + "/", "name": p["name"], "count": k, "body": "", "material": p.get("material") or "", "own": {}, "part": p["id"], "no": str(e)})
            continue
        mix = p if p.get("own_material") and not r["part"].get("weld") else r["part"]
        out += inside(r["part"], r["params"], folder, mix, p["id"], p["name"], k, p.get("laser"))
    return out


def figures(shops, sid: str, material: str) -> tuple[dict, object]:
    """(lo del taller para ese material, `hole`). «Acero S235» usa lo escrito para «Acero» si no tiene lo suyo."""
    names = [material] + sorted((m for m in shops.materials(sid) if material.casefold().startswith(m.casefold() + " ")), key=len, reverse=True) if material else []
    got = next((s for m in names if (s := shops.laser(sid, m))["plates"] or s["max"]), None) or shops.laser(sid, material)

    def hole(t: float) -> tuple[float, bool]:
        return next((x for m in names if (x := least(shops, sid, m)(t))[1]), None) or least(shops, sid, material)(t)
    return got, hole


def one(engine, t: dict, shop: dict | None = None, hole=None, density: float | None = None, rule: dict | None = None, cancel=None, seen: dict | None = None) -> dict:
    """Una fila: {…t, kind: flat|raw|sheet|no, t, size, weight, piece_weight, sketch, say, why, o, p, r}. Nunca lanza por una pieza que no se puede."""
    row = {k: v for k, v in t.items() if k != "plan"} | {"kind": "no", "t": None, "size": None, "weight": None, "piece_weight": None, "sketch": None, "say": "", "why": t.get("no", ""), "o": None, "p": None, "r": None}
    if t.get("no"):
        return row
    own = clean(t.get("own"))
    try:
        k = json.dumps([t["plan"], t["body"], own.get("n")], sort_keys=True, default=str)
        o = (seen or {}).get(k) or look(engine, t["plan"], t["body"], own.get("n"), cancel=cancel)
        if seen is not None:
            seen[k] = o
        if "how" not in own and not plain(o) and any(x["kind"] == "cylinder" for x in o["other"]):      # ¿es una chapa plegada?
            try:
                sh = S.read(engine, t["plan"], t["body"], cancel=cancel)
                u = S.unfold_in(engine, sh, rule, None, S.inside(sh), cancel=cancel) if S.folds(sh) else None
            except ValueError:
                u = None
            if u and u["ok"] and u["bends"]:
                kg = None if density is None else o["volume"] * density * 1e-9
                k = len({b["n"] for b in u["bends"]})
                return {**row, "kind": "sheet", "t": round(sh["t"], 3), "size": u["size"], "weight": kg, "piece_weight": kg, "sketch": u["sketch"], "o": o, "u": u,
                        "say": "Desplegada · " + _many(k, "1 pliegue", "pliegues"), "why": _thick(sh["t"], shop)}
        p = propose(o, own, shop, hole)
        r = cut(engine, t["plan"], t["body"], o, p, density, cancel=cancel)
    except ValueError as e:
        return {**row, "why": str(e)}
    bad = next((n["text"] for n in p["notes"] if n["code"] in ("thick", "max", "bar")), "")
    kind = "flat" if p["flat"] else "raw"
    left = [x["name"] for x in p["things"] if x["key"].split(":")[0] in ("thread", "sink", "bore", "blind") or x.get("small")]
    say = ("Se mecaniza después" if kind == "raw" else (", ".join(left[:3]) + ": se acaba después") if left else "Tal cual")
    return {**row, "kind": kind if not (bad and "how" not in own) and r["ok"] else "no", "t": round(p["plate"], 3), "size": r["size"], "weight": r["weight"], "piece_weight": r["piece_weight"],
            "sketch": r["sketch"], "say": say, "why": r["why"] or bad, "o": o, "p": p, "r": r}


def _thick(t: float, shop: dict | None) -> str:
    most = (shop or {}).get("max")
    return f"Son {num(t)} mm y tu taller corta {num(most)}" if most and t > most + SAME else ""


def twins(rows: list[dict]) -> list[dict]:
    """Las iguales, en una fila con su cuenta: mismo material, grueso, medida y área, y los mismos huecos a las mismas distancias."""
    out: dict = {}
    for r in rows:
        k = (r["key"],) if r["kind"] == "no" else (r["kind"], r["material"], r["t"], _shape(r["sketch"]), str(sorted((clean(r["own"]).get("do") or {}).items())))
        if k in out:
            out[k]["count"] += r["count"]
            out[k]["same"].append(r["key"])
            base = re.sub(r" \d+$", "", out[k]["name"])
            if base == re.sub(r" \d+$", "", r["name"]):           # «Pie 1», «Pie 2»… son «Pie» × 4
                out[k]["name"] = base
        else:
            out[k] = {**r, "same": [r["key"]]}
    return list(out.values())


def _shape(sk: dict) -> tuple:
    """Lo que no cambia al girar un contorno ni al darle la vuelta: largo y forma de cada curva y su distancia al centro."""
    from sketch2d import geom as GE
    cs = [(e["type"], e.get("layer"), GE.curve(sk, e)) for e in M.curves(sk)]
    mids = [c.point((c.t0 + c.t1) / 2) if hasattr(c, "t0") else c.point(0.0) for _k, _l, c in cs]
    lens = [c.length() for _k, _l, c in cs]
    w = sum(lens) or 1.0
    m = [sum(p[i] * ln for p, ln in zip(mids, lens)) / w for i in (0, 1)]
    return tuple(sorted((k, layer or "", round(ln, 2), 0.0 if k == "circle" else round(math.dist(p, m), 2)) for (k, layer, _c), ln, p in zip(cs, lens, mids)))
