"""Lo hecho a mano en una joya, encima de la receta de Joyería (sin Qt ni OCCT): qué viaja a FORMS y a SCULPT, y qué vuelve (D-370, D-373).

    ring["hand"] = {"form": {"extras": [operaciones], "params": {medida: valor}, "changed": {clave: operación}, "gone": [clave], "look": {…}, "sink"},
                    "relief": huella}                     # el relieve de SCULPT (`relief`), en un archivo aparte
    ring["extra"] = [{"id", "of", "stone", "o", "n", "x", "hold", "under"}]     # las gemas engastadas en FORMS, en los ejes del anillo

La receta nuestra se rehace siempre desde lo elegido; aquí solo se guarda la **diferencia**. Cada operación nuestra se reconoce por su nombre y su turno
(«@Aro#0»), no por su número: así lo añadido se pone igual sobre otra talla, otro ancho o la pieza fundida. Lo añadido se llama «+0», «+1»…
Las medidas con nombre que se cambian en FORMS vuelven a los mandos de Joyería (`FIELDS`); las que no pueden, se quedan en `params`.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re

import numpy as np

from forms import doc as D
from forms import gems as GM
from forms import stick as SK

from . import gems as G
from . import heads as H
from . import pieces as PC
from . import stones as ST

_ID = re.compile(r"(?<![\w@+])f(\d+)(?!\w)")
_TOKEN = re.compile(r"(@[^/#]+#\d+|\+\d+)(?![\w#])")
_TEXT = ("expr", "name", "text", "type")                       # aquí no hay identificadores
FIELDS = {"talla": ("size",), "ancho": ("band", "width"), "grueso": ("band", "thick")}
HEAD = {"piedra": ("stone", "w"), "largo": ("stone", "l"), "lejos": ("far",), "aire": ("setting", "air"), "pared": ("setting", "wall"), "apoyo": ("setting", "lip"), "garra": ("setting", "prong"),
        "inclina": ("setting", "tilt"), "corte": ("setting", "cut"), "cubre": ("setting", "cover"), "garras": ("setting", "count"),
        "sitio": ("at",), "cuantas": ("count",), "hueco": ("gap",)}
LOOK = ("paint", "groups", "color")


def bodies(cfg: str) -> str:
    """La carpeta de Joyería donde están las copias de otros diseños añadidas a las joyas (`cuerpos/<huella>.brep`)."""
    return os.path.join(cfg, "joyeria") if cfg else ""


def made(ring: dict | None) -> bool:
    """¿Hay algo hecho a mano?"""
    return bool(ring and ring.get("hand"))


def form(ring: dict) -> dict:
    return (ring.get("hand") or {}).get("form") or {}


def relief(ring: dict) -> str:
    return (ring.get("hand") or {}).get("relief") or ""


def clean(hand) -> dict:
    """Lo que vale de un `hand` leído de un archivo; vacío si nada."""
    if not isinstance(hand, dict):
        return {}
    out, f, sha = {}, hand.get("form"), hand.get("relief")
    if isinstance(f, dict):
        want = {"extras": list, "params": dict, "changed": dict, "gone": list, "look": dict}
        f = {k: copy.deepcopy(f[k]) if isinstance(f.get(k), t) else t() for k, t in want.items()}
        sink = hand["form"].get("sink")
        f["extras"] = [x for x in f["extras"] if isinstance(x, dict) and x.get("type") in D.TYPES]
        if any(f.values()):
            out["form"] = {**f, **({"sink": float(sink)} if type(sink) in (int, float) and 0 <= sink < 5 else {})}
    if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha):
        out["relief"] = sha
    return out


def clean_extra(items) -> list[dict]:
    out = []
    for g in items if isinstance(items, list) else ():
        try:
            v = {k: [float(x) for x in g[k]] for k in ("o", "n", "x")}
            if any(len(x) != 3 or not all(map(math.isfinite, x)) for x in v.values()):
                continue
            under = g.get("under")
            out.append({"id": str(g["id"]), "of": str(g["of"]), "stone": ST.clean(g["stone"]), **v, "hold": str(g.get("hold", "beads")),
                        "under": float(under) if type(under) in (int, float) and math.isfinite(under) else None, "gap": float(g.get("gap") or 0)})
        except (KeyError, TypeError, ValueError):
            continue
    return out


# ------------------------------------------------------------------ nombres que valen en otra receta
def _walk(v, fn):
    if isinstance(v, dict):
        return {fn(k): (x if k in _TEXT and isinstance(x, str) else _walk(x, fn)) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_walk(x, fn) for x in v]
    return fn(v) if isinstance(v, str) else v


def _keys(part: dict) -> dict[str, str]:
    """{id: «@nombre#turno»} de una receta nuestra."""
    n, out = {}, {}
    for f in part["features"]:
        name = str(f.get("name") or f["type"]).replace("/", " ").replace("#", " ")
        out[f["id"]] = f"@{name}#{n.get(name, 0)}"
        n[name] = n.get(name, 0) + 1
    return out


def _pack(v, ids: dict):
    return _walk(v, lambda s: _ID.sub(lambda m: ids.get(m[0], m[0]), s) if isinstance(s, str) else s)


def _unpack(v, ids: dict):
    return _walk(v, lambda s: _TOKEN.sub(lambda m: ids.get(m[1], m[1]), s) if isinstance(s, str) else s)


def _bare(f: dict) -> str:
    """Una operación sin lo que FORMS recoloca solo (los puntos de un croquis los mandan sus cotas) ni su nombre."""
    f = {k: v for k, v in f.items() if k != "name" and not (k == "off" and not v)}
    if isinstance(f.get("sketch"), dict):
        sk = f["sketch"]
        f["sketch"] = {"entities": [{k: v for k, v in e.items() if k not in ("p", "r")} for e in sk["entities"]],
                       **{k: v for k, v in sk.items() if k not in ("entities", "next")}}
    return json.dumps(f, sort_keys=True)


# ------------------------------------------------------------------ de Joyería a FORMS
def marks(ring: dict) -> list[dict]:
    """Las gemas nuestras para que FORMS las enseñe, con sus medidas en cuentas: si allí se cambia una, se mueven con ella."""
    def one(gid, stone, n, turn, z="alto", w="piedra"):
        s = ST.clean(stone)
        return {"id": gid, "gem": s["gem"], "stone": {k: s[k] for k in ("table", "crown", "pavilion", "girdle")}, "w": n(w), "z": n(z), "turn": n(turn),
                **({"cut": "oval", "l": n("largo"), "along": not ring["setting"]["across"]} if s["cut"] == "oval" else {})}
    from .heads import Names
    pre, out = G.prefixes(ring), []
    if ring["stone"]:
        out.append(one("", ring["stone"], Names({}), "0"))
    if PC.ours(ring):                                          # la hilera de una pulsera la pone FORMS
        return out
    for g in ring["groups"]:
        if g["kind"] == "halo":                                # FORMS las pone él
            continue
        n, k = Names({}, pre[g["id"]]), g["count"] if g["kind"] == "row" else 1
        if G.middle(ring, g):
            at = [f"({i}-({k}-1)/2)*paso" for i in range(k)]
        else:
            at = [f"{s}(angulo{f'+{i}*paso' if i else ''})" for s in G.SIDE[g["side"]] for i in range(k)]
        out += [one(g["id"], g["stone"], n, a) for a in at]
    return out


def apply(part: dict, ring: dict, cast: dict | None = None) -> dict:
    """La receta nuestra (`rings.base`) con lo añadido en FORMS encima. Con `cast`, las gemas engastadas allí llevan su metal de más."""
    f = form(ring)
    if not f:
        return part
    ids = {v: k for k, v in _keys(part).items()}
    for k, v in f["params"].items():
        part["params"][k] = copy.deepcopy(v)
    for k in f["gone"]:
        if k in ids:
            D.get(part, ids[k])["off"] = True
    for k, x in f["changed"].items():
        if k in ids:
            at = next(i for i, y in enumerate(part["features"]) if y["id"] == ids[k])
            part["features"][at] = {**_unpack(x, ids), "id": ids[k]}
    for i, x in enumerate(f["extras"]):
        ids[f"+{i}"] = f"f{part['next'] + i}"
    for x in f["extras"]:
        y = {k: v for k, v in _unpack(x, ids).items() if k not in ("id", "type")}
        if x["type"] == "gems" and cast:
            y["make"] = {"polish": cast["out"], "extra": cast["extra"], "seat": cast["seat"]}
        if x["type"] == "stick" and cast:
            y["make"] = {"polish": cast["out"]}
        if x["type"] == "relief" and cast and x.get("deep", True):         # al pulir se va la cara y el fondo se queda: se hunde eso de más
            y["depth"] = _deeper(y["depth"], "pulido_dentro" if not PC.ours(ring) and inside(ring, x["p"]) else "pulido")
        D.add(part, x["type"], **y)
    part.update(_unpack(f["look"], ids))
    return part


def _deeper(depth, more: str) -> dict:
    return {"expr": f"({depth['expr'] if isinstance(depth, dict) else repr(float(depth))})+{more}"}


def inside(ring: dict, p: list) -> bool:
    """¿Ese punto está por dentro del aro, donde toca la piel?"""
    from . import rings as R
    v = R.values(ring)
    if not PC.ours(ring):
        return math.hypot(p[0], p[2]) < v["radio"] + (0.26 if ring["band"]["type"] == "comfort" else 0.1) * v["grueso"]
    return ring["kind"] == "bracelet" and ring["base"] in PC.RIGID and PC.within(ring, p)


def bent(ring: dict) -> bool:
    """¿Se ha tocado en FORMS alguna operación nuestra? Entonces la fundida no se puede dibujar aparte: sale de la terminada, engordada."""
    f = form(ring)
    return bool(f and (f["changed"] or f["gone"]))


# ------------------------------------------------------------------ de FORMS a Joyería
def take(ring: dict, part: dict, gems: dict | None, sink: float) -> tuple[dict, dict]:
    """El anillo con lo que vuelve de FORMS. `gems` = las gemas que ha puesto el motor (`result["gems"]`). Devuelve (anillo, {"named": [medidas que han
    vuelto], "extras": n, "changed": n}). Lo que no cambia nada, no deja rastro."""
    from . import rings as R
    bare = {k: v for k, v in ring.items() if k not in ("hand", "extra")}
    sent = D.clean_part(R.base(bare, sink=sink))
    now, named = copy.deepcopy(bare), []
    pre = G.prefixes(ring)
    fields = PC.fields(now) if PC.ours(now) else FIELDS
    spots = [(k, now, p) for k, p in fields.items()] + [(k, now, p) for k, p in HEAD.items() if ring["stone"]]
    spots += [(f"{pre[g['id']]}_{k}", g, p) for g in now["groups"] for k, p in HEAD.items()]
    before = form(ring).get("params") or {}
    for name, box, path in spots:
        a, b = sent["params"].get(name), part["params"].get(name)
        if a is None or b is None or a == b or b == before.get(name):
            continue
        v = b.get("value")
        try:
            was = copy.deepcopy(now)
            for k in path[:-1]:
                box = box[k]
            if type(v) not in (int, float) or path[-1] not in box:
                continue
            box[path[-1]] = int(v) if type(box[path[-1]]) is int else float(v)
            R.clean(now)
            named.append(name)
        except (ValueError, KeyError, TypeError):              # Joyería no lo admite: se queda como medida de FORMS
            now.clear()
            now.update(was)
            return _rest(ring, bare, sent, part, gems, sink, [])
    return _rest(ring, R.clean(now), sent, part, gems, sink, named)


def _stone(g: dict, a: dict) -> dict:
    """La piedra de una gema que ha puesto el motor, con su talla y su largo."""
    cut = a.get("cut") or "brilliant"
    return {**{k: g["stone"][k] for k in ("table", "crown", "pavilion", "girdle") if k in g["stone"]}, "cut": cut, "gem": g["gem"], "w": a["w"],
            **({"l": max(a.get("l", a["w"]), a["w"])} if cut != "brilliant" else {})}


def _rest(ring: dict, now: dict, sent: dict, part: dict, gems, sink: float, named: list) -> tuple[dict, dict]:
    """Lo que no son mandos. Las operaciones se comparan con las que se mandaron; las medidas, con las del anillo de ahora."""
    from . import rings as R
    want = D.clean_part(R.base(now, sink=sink))
    keys, mine = _keys(sent), {f["id"]: f for f in sent["features"]}
    params = {k: v for k, v in part["params"].items() if want["params"].get(k) != v}
    extras = [f for f in part["features"] if f["id"] not in mine]
    ids = {**keys, **{f["id"]: f"+{i}" for i, f in enumerate(extras)}}
    have = {f["id"]: f for f in part["features"]}
    out = {"extras": [{k: v for k, v in _pack(f, ids).items() if k != "id"} for f in extras], "params": copy.deepcopy(params),
           "changed": {keys[k]: _pack(have[k], ids) for k, f in mine.items() if k in have and _bare(have[k]) != _bare(f)},
           "gone": [keys[k] for k in mine if k not in have],
           "look": {k: _pack(part[k], ids) for k in LOOK if part.get(k) and part.get(k) != want.get(k)}, "sink": sink}
    new = {**copy.deepcopy(now)}
    hand = {"relief": relief(ring)} if relief(ring) else {}
    if any(out[k] for k in ("extras", "params", "changed", "gone")):
        hand["form"] = out
    if hand:
        new["hand"] = hand
    new["extra"] = []
    for fid, g in (gems or {}).items():
        if fid in mine:                                        # las del halo son nuestras
            continue
        name = ids.get(fid, fid)
        for i, a in enumerate(g["at"]):
            new["extra"].append({"id": f"{name}-{i}", "of": name, "stone": _stone(g, a), "o": a["o"], "n": a["n"],
                                 "x": a["x"], "hold": g["hold"], "under": a["under"], "gap": g["gap"]})
    return R.clean(new), {"named": named, "extras": len(extras), "changed": len(out["changed"]) + len(out["gone"])}


# ------------------------------------------------------------------ al cambiar el aro
def moved(old: dict, new: dict) -> dict:
    """`new` = el mismo diseño con otro aro: lo engastado en FORMS guarda su distancia por fuera desde lo más alto, y nada se escala."""
    from . import rings as R
    if not made(old) and not old.get("extra"):
        return new
    a, b = R.values(old), R.values(new)
    if PC.ours(new):
        if new["base"] not in PC.RIGID or new["kind"] != "bracelet":
            return {**copy.deepcopy(new), **{k: copy.deepcopy(old[k]) for k in ("hand", "extra") if k in old}}
        (ra, ca), (rb, cb) = ((x["radio_frente"] + x["grueso"], -x["centro"]) for x in (a, b))
    else:
        ra, rb, ca, cb = a["aro_fuera"], b["aro_fuera"], 0.0, 0.0

    def spin(p, v=None):
        t = math.atan2(p[0], p[2] - ca)
        r, t2 = math.hypot(p[0], p[2] - ca) + rb - ra, t * ra / rb
        if v is None:
            return [r * math.sin(t2), p[1], r * math.cos(t2) + cb]
        d = t2 - t
        return [v[0] * math.cos(d) + v[2] * math.sin(d), v[1], v[2] * math.cos(d) - v[0] * math.sin(d)]
    out = copy.deepcopy(new)
    out["hand"], out["extra"] = copy.deepcopy(old.get("hand") or {}), copy.deepcopy(old.get("extra") or [])
    for x in form(out).get("extras", ()):
        if x["type"] == "gems":
            x["start"], x["d"] = spin(x["start"]), spin(x["start"], x["d"])
        elif x["type"] == "stick":
            x["p"], x["d"] = spin(x["p"]), spin(x["p"], x["d"])
        elif x["type"] == "relief":                            # lo grabado, a la misma distancia por fuera, y por dentro si estaba dentro
            q = spin(x["p"])
            if inside(old, x["p"]):
                k = b["grueso"] - a["grueso"]
                d = math.hypot(q[0], q[2] - cb)
                q = [q[0] * (d - k) / d, q[1], cb + (q[2] - cb) * (d - k) / d]
            x["p"] = q
    for g in out["extra"]:
        o = g["o"]
        g["n"], g["x"], g["o"] = spin(o, g["n"]), spin(o, g["x"]), spin(o)
        if g["under"] is not None:
            g["under"] += b["grueso"] - a["grueso"]
    return out


def without(ring: dict, relief_too: bool = True, form_too: bool = False) -> dict:
    """La joya sin el relieve, o sin nada de lo hecho a mano."""
    out = copy.deepcopy(ring)
    if form_too:
        out.pop("hand", None)
        out["extra"] = []
    elif relief_too and out.get("hand"):
        out["hand"].pop("relief", None)
        if not out["hand"]:
            out.pop("hand")
    return out


def paint_gems(ring: dict, of: str, gem: str) -> None:
    """Otra piedra para las engastadas en FORMS: solo cambia el color y el peso de las gemas, no el metal."""
    for g in ring.get("extra") or ():
        if g["of"] == of:
            g["stone"]["gem"] = gem
    for i, x in enumerate(form(ring).get("extras", ())):
        if of == f"+{i}" and x["type"] == "gems":
            x["gem"] = gem


def lines(ring: dict) -> dict[str, list[dict]]:
    """Las gemas de FORMS, por la operación que las puso: {"x0": [gemas], …}. El nombre va en los avisos, donde el de un grupo."""
    of: dict[str, list] = {}
    for g in ring.get("extra") or ():
        of.setdefault(g["of"], []).append(g)
    return {f"x{i}": v for i, v in enumerate(of.values())}


def called(items: list[dict]) -> str:
    """«3 zafiros»."""
    k = ST.gem(items[0]["stone"]["gem"])["name"].lower()
    return f"{len(items)} {plural(k, len(items))}"


def apart(a: dict, b: dict) -> float:
    """Metal entre dos gemas, de filetín a filetín; negativo = se tocan."""
    return GM.between(*({"o": g["o"], "x": g.get("x", (1, 0, 0)), "w": g["stone"]["w"], "l": g["stone"].get("l", g["stone"]["w"]), "cut": g["stone"].get("cut")} for g in (a, b)))


def ours(ring: dict) -> list[dict]:
    """Las gemas de Joyería, contadas como las de FORMS: {"id", "o", "stone"}."""
    from . import rings as R
    mine = PC.stones({**ring, "extra": []}) if PC.ours(ring) else R.stones_at({**ring, "extra": []})
    return [{"id": p["id"], "stone": p["stone"], "o": p["at"].tolist(), "x": p["m"][0].tolist()} for p in mine]


def shape(ring: dict):
    """Lo hecho a mano que cambia el metal: el color de una gema no lo cambia."""
    f = form(ring)
    return ring.get("hand") and [[{k: v for k, v in x.items() if k != "gem"} for x in f.get("extras", ())], f.get("params"), f.get("changed"), f.get("gone"), relief(ring)]


def kinds(ring: dict, cast: dict | None, pos, tri) -> np.ndarray:
    """Qué es cada triángulo (`quick.kinds`); lo que no está junto a un engaste nuestro es del aro, aunque sobresalga."""
    from . import quick as Q
    from . import rings as R
    out, mid = Q.kinds(ring, cast, pos, tri), pos[tri].mean(axis=1)
    if PC.ours(ring):
        return out
    near = np.zeros(len(tri), bool)
    for p in G.placed(ring, R.values(ring, cast)):
        q = mid @ G.turn(p["angle"]).T
        most = max([H.reach(p["stone"], p["setting"], True), *(p.get("halo") or {}).get("out", ())])
        near |= (np.hypot(q[:, 0], q[:, 1]) < most + 0.8) & (q[:, 2] > 0)
    out[~near] = 0
    return out


def rows(ring: dict) -> list[tuple[str, str, str]]:
    """De qué está hecha: [(qué, módulo, para qué sirve)]."""
    n, m = G.total({**ring, "extra": []}), {}
    out = [((PC.BASES[ring["kind"]][ring["base"]] if PC.ours(ring) else "Aro") + (f" y {n} gema{'s' * (n != 1)}" if n else ""), "Joyería", "jewelry")]
    for g in ring.get("extra") or ():
        k = ST.gem(g["stone"]["gem"])["name"].lower()
        m[k] = m.get(k, 0) + 1
    out += [(f"{k} {plural(name, k)}", "FORMS", "forms") for name, k in m.items()]
    f = form(ring)
    others = [x for x in f.get("extras", ()) if x["type"] not in ("gems", "sketch", "stick")]
    n = {}
    for x in f.get("extras", ()):
        if x["type"] == "stick":
            n[SK.name(x)] = n.get(SK.name(x), 0) + 1
    out += [(f"{t} (×{k})" if k > 1 else t, "FORMS", "forms") for t, k in n.items()]
    if others:
        out.append((", ".join(dict.fromkeys(x.get("name") or D.NAMES[x["type"]] for x in others)), "FORMS", "forms"))
    if f.get("changed") or f.get("gone") or f.get("params"):
        out.append(("Medidas cambiadas en su receta", "FORMS", "forms"))
    if relief(ring):
        out.append(("Relieve", "SCULPT", "sculpt"))
    return out


def plural(name: str, n: int) -> str:
    """«3 zafiros», «2 rubíes»."""
    if n == 1:
        return name
    first, _, rest = name.partition(" ")
    many = first + ("es" if first[-1] in "ílnrd" else "s")
    return many + (" " + rest if rest else "")
