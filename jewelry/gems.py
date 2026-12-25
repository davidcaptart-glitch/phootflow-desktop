"""Las demás gemas de una joya, por grupos (sin Qt ni OCCT): dónde van, si caben y cuál es la más grande que cabe.

    {"id": "g1", "kind": "sides", "at": 4.9, "stone": {…}, "setting": {"type": "prongs" | "bezel", …}}      # una a cada lado de la central
    {"id": "g2", "kind": "row", "at": 8.1, "stone": {…}, "count": 4, "gap": 0.15}                            # en fila por el aro, con granos

    {"id": "g3", "kind": "halo", "stone": {…}, "gap": 0.12, "far": None}                                     # alrededor de la central, tantas como quepan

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
from forms import gems as GM

from . import heads as H
from . import pieces as PC
from . import stones as ST

SIDE = {"both": ("", "-"), "right": ("",), "left": ("-",)}      # el signo de su ángulo en cada lado
KINDS = {"sides": "Laterales", "row": "Hilera", "halo": "Halo"}
ONE = {"sides": "lateral", "row": "hilera", "halo": "halo"}                    # su nombre delante de cada medida en FORMS
GAP = {"sides": 0.5, "row": 0.3}                               # mm libres hasta lo de al lado al ponerlas: un dibujo de partida, no un mínimo
ROW = {"w": 1.5, "count": 4, "gap": 0.15}
SIDES = {"w": 3.0}
HALO = {"w": 1.3, "gap": 0.12, "clear": 0.1, "rim": 0.2, "deep": 0.75}      # clear = mm entre el engaste de la central y sus gemas; deep = grueso de la mesa, según su gema
SINK = 0.09                                                    # cuánto se hunde el filetín de una hilera en el aro, según su ancho
HOLD = 0.04                                                    # lo que monta cada grano sobre la piedra, según su ancho
MOST = 60                                                      # gemas de una hilera


def new(ring: dict, kind: str) -> dict:
    """Un grupo nuevo, puesto a continuación de lo que ya hay."""
    base = next((g["stone"] for g in reversed(ring.get("groups") or [])), None) or ring.get("stone") or {}
    stone = {"cut": "brilliant", "gem": base.get("gem", "diamond"), "w": {"sides": SIDES, "row": ROW, "halo": HALO}[kind]["w"]}
    ids = {g["id"] for g in ring.get("groups") or []}
    gid = next(f"g{i}" for i in range(1, 99) if f"g{i}" not in ids)
    if kind == "halo":
        return {"id": gid, "kind": kind, "stone": stone, "gap": HALO["gap"], "far": None}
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
            raise ValueError("De momento, en laterales, hileras y halos solo hay brillante redondo")
        if kind == "halo":
            if not ring["stone"]:
                raise ValueError("El halo va alrededor de una piedra central: ponla antes")
            if any(x["kind"] == "halo" for x in out):
                raise ValueError("De momento, un solo halo")
            if s["w"] > 3:
                raise ValueError("Las gemas de un halo van hasta 3 mm")
            far = g.get("far")
            if far is not None and (type(far) not in (int, float) or not 0 <= far <= 5):
                raise ValueError("El halo va de 0 a 5 mm de la central")
            one = {"id": gid, "kind": kind, "side": "both", "at": 0.0, "stone": s, "gap": H.number(g, "gap", HALO["gap"]), "far": far if far is None else float(far)}
            n = halo_count(ring, one)
            if not 6 <= n <= MOST:
                raise ValueError(f"Un halo lleva de 6 a {MOST} gemas, y así serían {n}")
            out.append({**one, "count": n})
            continue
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
    if g["kind"] == "halo":
        return g["count"]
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
    if PC.ours(ring):
        return sum(n for _s, n in stones(ring))
    return bool(ring["stone"]) + sum(many(ring, g) for g in ring["groups"]) + len(ring.get("extra") or ())


def stones(ring: dict) -> list[tuple[dict, int]]:
    """[(piedra, cuántas)], la central primero."""
    if PC.ours(ring):                                          # cada una, tantas veces como piezas lleva la joya
        n, mine = PC.many(ring), {}
        for p in PC.stones(ring):
            mine.setdefault(json.dumps(p["stone"], sort_keys=True), [p["stone"], 0])[1] += n
        return [(s, k) for s, k in mine.values()]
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
        if g["kind"] == "halo":
            x, y = ("largo", "piedra") if ring["setting"].get("across") else ("piedra", "largo") if "across" in ring["setting"] else ("piedra", "piedra")
            params.update({k: {"expr": v} if isinstance(v, str) else {"value": float(v)} for k, v in {
                "halo_piedra": g["stone"]["w"], "halo_lejos": halo_far(ring, g), "halo_borde": HALO["rim"], "halo_fondo": f"{HALO['deep']}*halo_piedra",
                "halo_alto": "alto-filetin/2-0.1*halo_piedra", "halo_x": f"{x}/2+halo_lejos+halo_piedra/2", "halo_y": f"{y}/2+halo_lejos+halo_piedra/2"}.items()})
            continue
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


# ------------------------------------------------------------------ el halo
def halo_far(ring: dict, g: dict) -> float:
    """mm del canto de la central a las gemas del halo: lo dicho, o justo por fuera de su engaste."""
    return g["far"] if g["far"] is not None else round(H.outer(ring["stone"], ring["setting"]) + HALO["clear"], 3)


def _halo_at(ring: dict, g: dict, n: int) -> list[tuple]:
    a, b = (h + halo_far(ring, g) + g["stone"]["w"] / 2 for h in H.half(ring["stone"], ring["setting"]))
    return GM.around(a, b, n)


def _tight(at: list[tuple]) -> float:
    return min(math.dist(p[:2], q[:2]) for p, q in zip(at, at[1:] + at[:1]))


@functools.lru_cache(512)
def _halo_count(key: str) -> int:
    a, b, step = json.loads(key)
    n = int(math.pi * (3 * (a + b) - math.sqrt((3 * a + b) * (a + 3 * b))) / step) + 1
    while n > 3 and n <= 4 * MOST and _tight(GM.around(a, b, n)) < step - 1e-9:
        n -= 1
    return n


def halo_count(ring: dict, g: dict) -> int:
    """Cuántas caben alrededor sin que quede menos hueco del pedido."""
    a, b = (h + halo_far(ring, g) + g["stone"]["w"] / 2 for h in H.half(ring["stone"], ring["setting"]))
    return _halo_count(json.dumps([a, b, g["stone"]["w"] + g["gap"]]))


def halo(ring: dict, vals: dict) -> dict | None:
    """El halo en números, en los ejes del anillo: {"id", "stone", "at": [(x, y, hacia dónde sigue)], "z" = alto de su mesa, "low", "out", "in" = medios ejes de
    la mesa, "gap" = el hueco más justo, "under" = metal bajo cada gema, "mid" = alto del filetín}."""
    g = next((g for g in ring["groups"] if g["kind"] == "halo"), None)
    if g is None:
        return None
    w, at, p, (hx, hy) = g["stone"]["w"], GM.around(vals["halo_x"], vals["halo_y"], g["count"]), vals["pulido"], H.half(ring["stone"], ring["setting"])
    far, inn = vals["halo_lejos"] + w + vals["halo_borde"] + p, halo_inner(ring) - p
    how = GM.shape("beads", w, g["stone"])
    return {"id": g["id"], "stone": g["stone"], "at": at, "z": vals["halo_alto"], "top": vals["halo_alto"] + p, "low": vals["halo_alto"] - vals["halo_fondo"] - p, "out": (hx + far, hy + far),
            "in": (hx + inn, hy + inn), "gap": _tight(at) - w, "under": vals["halo_fondo"] + how["low"], "mid": vals["halo_alto"] + how["mid"]}


def halo_inner(ring: dict) -> float:
    """Dónde empieza la mesa del halo, desde el canto de la central: metida en sus garras o en la pared de su chatón."""
    st = ring["setting"]
    return st["wall"] / 2 if st["type"] == "bezel" else -0.1


def halo_stones(ring: dict, vals: dict) -> list[dict]:
    """Las gemas del halo como las de `rings.stones_at`."""
    h = halo(ring, vals)
    return [{"id": h["id"], "stone": h["stone"], "setting": {"type": "beads"}, "angle": 0.0, "z": h["mid"], "m": np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]]),
             "at": np.array([x, y, h["mid"]])} for x, y, c, s in h["at"]] if h else []


def _halo_head(part: dict, vals: dict, ring: dict, g: dict, cast: dict | None, band: str) -> None:
    """Una mesa alrededor de la central, a la altura de su filetín y agarrada a su engaste, con las gemas del halo en granos."""
    name, n, st, h = label(ring, g["id"]), H.Names(part["params"]), ring["setting"], halo(ring, vals)
    inner = "pared/2-pulido" if st["type"] == "bezel" else "(-0.1)-pulido"
    hid = H._oval_ring(part, f"{name}: mesa", vals, n, H.plane_of(st), "halo_alto-halo_fondo-pulido", "halo_alto+pulido", "halo_lejos+halo_piedra+halo_borde+pulido", inner)
    make = {"make": {"polish": cast["out"], "extra": cast["extra"], "seat": cast["seat"]}} if cast else {}
    D.add(part, "gems", body=hid, loop={"a": "halo_x", "b": "halo_y", "z": "halo_alto"}, count=g["count"], w="halo_piedra", gap=max(h["gap"], 0.0), hold="beads", gem=g["stone"]["gem"],
          stone={k: g["stone"][k] for k in ("table", "crown", "pavilion", "girdle")}, name=f"{name}: gemas", **make)
    D.add(part, "combine", op="union", target=band, tools=[hid], name=f"{name}: unir")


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
        if g["kind"] == "halo":
            _halo_head(part, vals, ring, g, cast, band)
            continue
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
        if g["kind"] == "halo":                                # ya los lleva
            continue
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


def lay(m: np.ndarray, st: dict) -> np.ndarray:
    """Los ejes de una piedra puesta con esos: el largo de una oval, a lo largo del dedo salvo si va atravesada."""
    return m if st.get("across", True) else np.array([[0, 1.0, 0], [-1.0, 0, 0], [0, 0, 1.0]]) @ m


def spread(ring: dict, g: dict, v: dict) -> list[float]:
    """Los ángulos de las gemas de un grupo, de un lado al otro. `v` = sus medidas (`Names.local`)."""
    if middle(ring, g):
        return [(i - (g["count"] - 1) / 2) * v["paso"] for i in range(g["count"])]
    out = [v["angulo"]] if g["kind"] == "sides" else [v["angulo"] + i * v["paso"] for i in range(g["count"])]
    return sorted(-a if s else a for s in SIDE[g["side"]] for a in out)


def placed(ring: dict, vals: dict) -> list[dict]:
    """Cada gema de la joya: {"id" ("" = la central), "stone", "setting", "angle", "z" = alto del centro del filetín, "v" = sus medidas}."""
    pre = prefixes(ring)
    out = [{"id": "", "stone": ring["stone"], "setting": ring["setting"], "angle": 0.0, "z": vals["alto"], "v": vals, "halo": halo(ring, vals)}] if ring["stone"] else []
    for g in ring["groups"]:
        if g["kind"] == "halo":                                # va con la central (`halo`)
            continue
        v = H.Names({}, pre[g["id"]]).local(vals)
        out += [{"id": g["id"], "stone": g["stone"], "setting": g.get("setting") or {"type": "beads"}, "angle": a, "z": v["alto"], "v": v} for a in spread(ring, g, v)]
    return out


@functools.lru_cache(256)
def _balls(key: str) -> np.ndarray:
    """El engaste y su piedra hechos bolas [x, y, z, radio], de pie sobre su eje: lo que hay entre dos se mide restando."""
    stone, st, v, around = json.loads(key)
    h, w, out, (hx, hy) = ST.heights(stone), stone["w"] / 2, [], H.half(stone, st)
    t = np.linspace(0, 2 * math.pi, 72, endpoint=False)

    def loop(r, z, ball=0.0):                                  # `r` = del eje al canto de una redonda; en una oval, lo mismo desde su canto
        out.append(np.stack([(r + hx - w) * np.cos(t), (r + hy - w) * np.sin(t), np.full(72, v["alto"] + z if ball == 0 else z), np.full(72, ball)], axis=1))
    loop(1e-9, 0)
    for f in np.linspace(0, 1, 6):
        for k, z in ((1 - f, -h["edge"] + f * (h["culet"] + h["edge"])), (1 + f * (stone["table"] - 1), h["edge"] + f * (h["top"] - h["edge"]))):
            out.append(np.stack([k * hx * np.cos(t), k * hy * np.sin(t), np.full(72, v["alto"] + z), np.zeros(72)], axis=1))
    if st["type"] == "prongs":
        from . import quick as Q
        for a, d, x_ in H.claws(v, st):
            a, (pts, rad) = math.radians(a), Q._axes(x_, None)
            for i, (p, q) in enumerate(zip(pts, pts[1:])):
                f = np.linspace(0, 1, max(2, math.ceil(math.dist(p, q) / 0.12)))
                x, z = p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])
                out.append(np.stack([x * math.cos(a) - d * math.sin(a), x * math.sin(a) + d * math.cos(a), z, np.full(len(f), rad if i == 0 else 0.95 * rad)], axis=1))
        for x, z in Q._rail_at(v):
            loop(w - x, z, v["galeria"] / 2)
    elif st["type"] == "bezel":
        for z in np.linspace(v["base"], v["borde"], max(2, math.ceil((v["borde"] - v["base"]) / 0.2))):
            loop(w + v["pared"], z - v["alto"])
    if around:
        (x, y), lo, hi = around
        out += [np.stack([x * np.cos(t), y * np.sin(t), np.full(72, z), np.zeros(72)], axis=1) for z in np.linspace(lo, hi, 5)]
    return np.concatenate(out)


def _ball(p: dict, side: int) -> np.ndarray:
    """Solo la mitad que mira a la vecina y un lado del aro: el otro es igual. `side` 0 = todas."""
    keep = ("alto", "base", "borde", "pared", "galeria", "garra", "garras", "giro", "inclina", "codo_x", "codo_z", "pie_x", "punta", "bisel", "corona", "piedra", "tabla", "filetin", "pulido")
    v, h = p["v"], p.get("halo")
    b = _balls(json.dumps([p["stone"], p["setting"], {k: v[k] for k in v if k in keep or k.startswith("par") and k != "pared"} | ({"pared": v["pared"]} if "pared" in v else {}),
                           h and [h["out"], h["low"], h["mid"] + 0.2 * h["stone"]["w"]]], sort_keys=True))
    return b[(b[:, 0] * side > -0.05) & (b[:, 1] > -0.05)] if side else b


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
    h, (hx, hy) = ST.heights(p["stone"]), H.half(p["stone"], p["setting"])
    c = balls[:, :3] @ turn(p["angle"]).T
    edge = np.interp(c[:, 2] - p["z"], [h["culet"], -h["edge"], h["edge"], h["top"]], [0, 1, 1, p["stone"]["table"]], left=-9, right=-9)
    deep = (edge - np.hypot(c[:, 0] / hx, c[:, 1] / hy)) * min(hx, hy)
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
    h = halo(ring, vals)
    if h:                                                      # el halo con su central, y consigo mismo
        b, w = _ball({**next(p for p in items if not p["id"]), "halo": None}, 0), h["stone"]["w"]
        b = b[(b[:, 2] + b[:, 3] > h["mid"] - 0.1 * w) & (b[:, 2] - b[:, 3] < h["mid"] + 0.2 * w)]
        xy = np.array([p[:2] for p in h["at"]])
        d = float((np.hypot(b[:, None, 0] - xy[None, :, 0], b[:, None, 1] - xy[None, :, 1]) - b[:, None, 3]).min()) - w / 2
        best["", h["id"]] = {"a": "", "b": h["id"], "gap": d, "angle": 0.0}
        best[h["id"], h["id"]] = {"a": h["id"], "b": h["id"], "gap": h["gap"], "angle": 0.0}
    return list(best.values())


def room(ring: dict, gid: str) -> float:
    """mm libres entre un grupo y lo de al lado hacia la piedra central (o, si no hay, consigo mismo)."""
    from . import rings as R
    mine = SIDE[group(ring, gid)["side"]]
    order = [""] * bool(ring["stone"]) + [g["id"] for g in sorted(ring["groups"], key=lambda g: g["at"]) if g["kind"] != "halo" and set(mine) & set(SIDE[g["side"]])]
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
        if go and g["kind"] != "halo" and not (g["kind"] == "row" and not ring["stone"] and len(out["groups"]) == 1):
            g["at"] = settle(out, g["id"], (keep or {}).get(g["id"], GAP[g["kind"]]))
    return out


def rooms(ring: dict) -> dict[str, float]:
    """{grupo: mm libres hasta lo de antes}: lo que hay que conservar al cambiar de talla."""
    return {g["id"]: d for g in ring["groups"] if g["kind"] != "halo" and math.isfinite(d := room(ring, g["id"]))}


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
        s.update(ST.resized(s, w))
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
