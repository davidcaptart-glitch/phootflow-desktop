"""El muñeco: medidas, posturas, límites de las articulaciones y arrastrar un punto. Solo números, sin ventanas.

Un personaje (`character`) es un dict sencillo: `body` (medidas), `pose` (ángulos), `face`, `hands` y `look`. `skeleton` lo
convierte en puntos en px del papel, con el pie en `base`.

Ángulos en grados desde la vertical hacia abajo, + a la derecha de la imagen. «Izquierda» y «derecha» son siempre las de la
imagen, tal como se ve: 0 y 1."""
from __future__ import annotations

import copy
import json
import math
import os
import re

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "illustration")
BODY = {"heads": 7.5, "wide": 1.0, "shoulders": 1.0, "hips": 1.0, "arms": 1.0, "legs": 1.0}
BODY_RANGE = {"heads": (2.5, 9.0), "wide": (.7, 1.4), "shoulders": (.6, 1.5), "hips": (.6, 1.6), "arms": (.7, 1.35),
              "legs": (.7, 1.3)}
AGES = (("bebe", "Bebé", {"heads": 4.0, "shoulders": .92, "arms": .95}), ("nino", "Niño", {"heads": 5.5}),
        ("joven", "Joven", {"heads": 6.5, "legs": 1.05}), ("adulto", "Adulto", {"heads": 7.5}),
        ("heroe", "Héroe", {"heads": 8.5, "shoulders": 1.18, "hips": .95}),
        ("muneco", "Muñeco", {"heads": 3.0, "arms": 1.3}))
SIDES = ("izquierda", "derecha")
LIMBS = {"E": ("ua", "S"), "W": ("fa", "E"), "K": ("th", "H"), "A": ("sh", "K")}     # punto → ángulo que mueve y de dónde cuelga
CHILD = {"ua": "fa", "th": "sh"}
STRETCH = (.5, 1.6)
_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,48}")


def _load(name: str, key: str) -> list[dict]:
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return json.load(f)[key]


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def wrap(a: float) -> float:
    """El mismo ángulo entre −180 y 180."""
    return (a + 180.0) % 360.0 - 180.0


# ---------------------------------------------------------------- datos
def clean_body(b: dict | None) -> dict:
    b = b if isinstance(b, dict) else {}
    return {k: round(_num(b.get(k), *BODY_RANGE[k], v), 4) for k, v in BODY.items()}


def clean_pose(p: dict | None) -> dict:
    """Una postura completa y sana; conserva su nombre y su id."""
    p = p if isinstance(p, dict) else {}
    out = {"id": str(p.get("id") or "")[:48], "name": str(p.get("name") or "")[:60]}
    out.update(ln=wrap(_num(p.get("ln"), -360, 360, 0)), ht=wrap(_num(p.get("ht"), -360, 360, 0)),
               up=_num(p.get("up"), 0, 3, 0), fs=_num(p.get("fs"), .3, 1, 1), side=int(_num(p.get("side"), -1, 1, 0)))
    for k in ("ua", "fa", "th", "sh"):
        v = p.get(k)
        v = v if isinstance(v, (list, tuple)) and len(v) == 2 else (0, 0)
        out[k] = [wrap(_num(x, -720, 720, 0)) for x in v]
    ln = p.get("len") if isinstance(p.get("len"), dict) else {}
    out["len"] = {k: _num(v, *STRETCH, 1.0) for k, v in ln.items() if k in {a + str(i) for a in ("ua", "fa", "th", "sh") for i in (0, 1)}}
    return out


def poses() -> list[dict]:
    return [clean_pose(p) for p in _load("posturas.json", "posturas")]


def pose_by(pid: str) -> dict:
    ps = poses()
    return next((p for p in ps if p["id"] == pid), ps[0])


def mirror(p: dict) -> dict:
    """La misma postura mirando al otro lado."""
    q = clean_pose(p)
    q["ln"], q["ht"], q["side"] = -q["ln"], -q["ht"], -q["side"]
    for k in ("ua", "fa", "th", "sh"):
        q[k] = [-q[k][1], -q[k][0]]
    q["len"] = {k[:-1] + str(1 - int(k[-1])): v for k, v in q["len"].items()}
    return q


# ---------------------------------------------------------------- el esqueleto
def measures(body: dict, h: float) -> dict:
    """Largos en px para una altura `h`. La cabeza es la medida: u = h / cabezas."""
    b = clean_body(body)
    N = b["heads"]
    u, k = h / N, max(0.0, min(1.0, (N - 1.6) / 5.9))              # k: 0 muñeco, 1 adulto
    ysh, yhip, foot = (1.18 + .17 * k) * u, N * (.60 - .08 * k) * u, .16 * u
    T, leg = yhip - ysh, h - yhip - foot
    more = min(leg * (b["legs"] - 1), T * .45)                      # piernas más largas = tronco más corto: la altura no cambia
    return {"u": u, "k": k, "N": N, "h": h, "foot": foot, "ysh": ysh, "T": T - more, "leg": leg + more,
            "sw": (.62 + .36 * k) * u * b["wide"] * b["shoulders"], "hw": (.36 + .14 * k) * u * b["wide"] * b["hips"],
            "ua": T * .80 * b["arms"], "fa": T * .72 * b["arms"], "th": (leg + more) * .52, "sh": (leg + more) * .48}


def _v(a: float, n: float) -> tuple[float, float]:
    r = math.radians(a)
    return math.sin(r) * n, math.cos(r) * n


def skeleton(body: dict, pose: dict, h: float = 1000.0, cx: float = 0.0, base: float = 0.0) -> dict:
    """Puntos en px: hip, neck, C (centro de la cabeza) y, por parejas [izquierda, derecha], S hombros, H caderas,
    E codos, W muñecas, K rodillas y A tobillos. El pie más bajo pisa en `base`, salvo si la postura salta."""
    p, m = clean_pose(pose), measures(body, h)
    ln = p["len"]
    neck = _v(180 - p["ln"], m["T"])
    a = math.radians(p["ln"])
    J = {"hip": (0.0, 0.0), "neck": neck, "H": [(s * m["hw"], 0.0) for s in (-1, 1)],
         "S": [(neck[0] + s * m["sw"] * math.cos(a), neck[1] + s * m["sw"] * math.sin(a)) for s in (-1, 1)],
         "E": [], "W": [], "K": [], "A": []}
    for i in (0, 1):
        for pt in ("E", "W", "K", "A"):
            ang, frm = LIMBS[pt]
            d = _v(p[ang][i], m[ang] * ln.get(f"{ang}{i}", 1.0) * (p["fs"] if ang == "th" else 1.0))
            o = J[frm][i]
            J[pt].append((o[0] + d[0], o[1] + d[1]))
    d = _v(180 - p["ln"] - p["ht"], m["ysh"] - .5 * m["u"])
    J["C"] = (neck[0] + d[0], neck[1] + d[1])
    oy = base - (max(y for _x, y in J["A"]) + m["foot"]) - p["up"] * m["u"]
    J = {k: [(x + cx, y + oy) for x, y in v] if isinstance(v, list) else (v[0] + cx, v[1] + oy) for k, v in J.items()}
    J.update(m, tilt=p["ln"] + p["ht"], base=base, cx=cx, up_pose=p["up"], side=p["side"])
    return J


def point(J: dict, key: str) -> tuple[float, float]:
    """«W1» = muñeca derecha; «C», «neck», «hip»."""
    return J[key[0]][int(key[1])] if key[-1:] in "01" else J[key]


def handles(J: dict) -> list[str]:
    return [k + str(i) for k in ("H", "K", "A", "S", "E", "W") for i in (0, 1)] + ["neck", "C"]


# ---------------------------------------------------------------- límites
def limit(pose: dict, key: str) -> tuple[float, float] | None:
    """Entre qué ángulos (los de la postura, absolutos) se mueve ese punto sin forzarlo. None = no tiene."""
    p = clean_pose(pose)
    k, i = key[:1], int(key[-1]) if key[-1:] in "01" else 0
    s = p["side"]
    if k == "W":                                                   # el codo dobla hacia delante; de frente, a los dos lados
        lo, hi = (-150, 150) if not s else ((-10, 150) if s > 0 else (-150, 10))
        return p["ua"][i] + lo, p["ua"][i] + hi
    if k == "A":                                                   # la rodilla, hacia atrás
        lo, hi = (-140, 140) if not s else ((-150, 10) if s > 0 else (-10, 150))
        return p["th"][i] + lo, p["th"][i] + hi
    if k == "K":
        lo, hi = ((-100, 45) if i == 0 else (-45, 100)) if not s else ((-45, 125) if s > 0 else (-125, 45))
        return p["ln"] + lo, p["ln"] + hi
    if key == "C":
        return -45.0, 45.0
    if key == "neck":
        return (-40.0, 40.0) if not s else ((-30.0, 90.0) if s > 0 else (-90.0, 30.0))
    return None


def _angle_of(p: dict, key: str) -> float | None:
    if key == "C":
        return p["ht"]
    if key == "neck":
        return p["ln"]
    a = LIMBS.get(key[:1])
    return p[a[0]][int(key[1])] if a else None


_SAY = {"W": "El codo se dobla demasiado", "A": "La rodilla se dobla demasiado", "K": "La cadera se abre demasiado",
        "C": "El cuello se dobla demasiado", "n": "El tronco se dobla demasiado"}


def strained(pose: dict) -> list[dict]:
    """Lo que está forzado: [{key, text, by}] con los grados que se pasa. Avisa; nunca lo impide."""
    p, out = clean_pose(pose), []
    for key in ("W0", "W1", "A0", "A1", "K0", "K1", "neck", "C"):
        lo, hi = limit(p, key)
        a = _angle_of(p, key)
        mid = (lo + hi) / 2
        by = abs(wrap(a - mid)) - (hi - lo) / 2
        if by > .5:
            side = f" ({SIDES[int(key[1])]})" if key[-1] in "01" else ""
            out.append({"key": key, "text": _SAY[key[0]] + side, "by": round(by, 1)})
    return out


# ---------------------------------------------------------------- arrastrar
def drag_pose(body: dict, pose: dict, key: str, xy: tuple, J: dict, keep_length: bool = True) -> dict:
    """La postura con ese punto llevado hacia `xy`. Con `keep_length` solo gira; sin él, también se alarga o se acorta."""
    p = clean_pose(pose)
    p["id"] = p["name"] = ""
    k = key[:1]
    if key == "C":
        n = J["neck"]
        p["ht"] = wrap(180 - math.degrees(math.atan2(xy[0] - n[0], xy[1] - n[1])) - p["ln"])
        return p
    if key == "neck" or k == "S":
        o, q = J["hip"], point(J, key)
        d = wrap(math.degrees(math.atan2(q[0] - o[0], q[1] - o[1]) - math.atan2(xy[0] - o[0], xy[1] - o[1])))
        p["ln"] = wrap(p["ln"] + d)
        p["ua"], p["fa"] = [wrap(a - d) for a in p["ua"]], [wrap(a - d) for a in p["fa"]]   # los brazos van con el tronco
        return p
    if k not in LIMBS:
        return p
    ang, frm = LIMBS[k]
    i = int(key[1])
    o = J[frm][i]
    dx, dy = xy[0] - o[0], xy[1] - o[1]
    n = math.hypot(dx, dy)
    if n < 1e-6:
        return p
    a = math.degrees(math.atan2(dx, dy))
    kid = CHILD.get(ang)
    if kid:                                                        # al mover el codo, el antebrazo va con él
        p[kid][i] = wrap(p[kid][i] + a - p[ang][i])
    p[ang][i] = wrap(a)
    if not keep_length:
        full = measures(body, J["h"])[ang] * (p["fs"] if ang == "th" else 1)
        p["len"][f"{ang}{i}"] = round(min(STRETCH[1], max(STRETCH[0], n / full)), 4)
    return p


MEASURE_OF = {"S": "shoulders", "H": "hips", "E": "arms", "W": "arms", "K": "legs", "A": "legs", "C": "heads"}


def drag_body(body: dict, pose: dict, key: str, xy: tuple, J: dict) -> dict:
    """Las medidas con ese punto llevado a `xy`: hombros, cadera, brazos, piernas o (la cabeza) cuántas cabezas mide."""
    b = clean_body(body)
    what = MEASURE_OF.get(key[:1]) if key != "neck" else None
    if what is None:
        return b
    m = measures(b, J["h"])
    if what in ("shoulders", "hips"):
        o, now = (J["neck"], m["sw"]) if what == "shoulders" else (J["hip"], m["hw"])
        b[what] *= math.dist(xy, o) / max(1e-6, now)
    elif what == "arms":
        o = J["S"][int(key[1])]
        b[what] *= math.dist(xy, o) / max(1e-6, math.dist(point(J, key), o))
    elif what == "legs":                                           # los pies no se mueven del suelo: sube o baja la cadera
        b[what] += (xy[1] - point(J, key)[1]) / max(1e-6, m["leg"])
    else:                                                          # bajar la cara = cabeza más grande = menos cabezas
        top = J["C"][1] - .5 * J["u"]
        b[what] = J["h"] / max(1e-6, 2 * (xy[1] - top))
    return clean_body(b)


def say(key: str, v: float) -> str:
    """La medida con palabras: «normal», «un poco largas», «6,5 cabezas»."""
    if key == "heads":
        return f"{v:.1f}".replace(".", ",").replace(",0", "") + " cabezas"
    word = {"wide": ("delgado", "ancho"), "shoulders": ("estrechos", "anchos"), "hips": ("estrecha", "ancha"),
            "arms": ("cortos", "largos"), "legs": ("cortas", "largas")}[key][v > 1]
    d = abs(v - 1)
    return "normal" if d < .03 else ("un poco " if d < .12 else "muy " if d > .28 else "") + word


# ---------------------------------------------------------------- personajes
def clean_character(c: dict | None) -> dict:
    from illustration import face as F, figure as G, hands as M
    c = c if isinstance(c, dict) else {}
    ps = c.get("pose")
    return {"id": str(c.get("id") or "")[:48], "name": str(c.get("name") or "Personaje")[:80],
            "group": str(c.get("group") or "")[:40], "style": c.get("style") if c.get("style") in G.STYLES else G.DEFAULT_STYLE,
            "age": c["age"] if c.get("age") in ("adulto", "nino") else "nino" if c.get("id") == "nina" else "adulto",
            "body": clean_body(c.get("body")), "pose": pose_by(ps) if isinstance(ps, str) or not ps else clean_pose(ps),
            "face": F.clean(c.get("face") or {"mood": c.get("mood")}), "hands": M.clean(c.get("hands")),
            "look": G.clean_look(c.get("look")), "back": clean_back(c.get("back"))}


def clean_back(b) -> dict:
    """El fondo de cómic: {kind: puntos, liso o nada, colors: [fondo, puntos]}."""
    b = b if isinstance(b, dict) else {}
    cs = b.get("colors")
    ok = isinstance(cs, (list, tuple)) and len(cs) == 2 and all(isinstance(x, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", x) for x in cs)
    return {"kind": b.get("kind") if b.get("kind") in ("puntos", "liso", "nada") else "nada", "colors": [x.upper() for x in cs] if ok else ["#9DF3F0", "#6FDCDD"]}


def characters(style: str = "plano") -> list[dict]:
    """Los de partida, en ese estilo. En cómic, con sus propias medidas, colores y fondo (`comic` en el archivo)."""
    out = []
    for c in _load("personajes.json", "personajes"):
        x = c.get(style) if style != "plano" else {}
        if x is not None and c.get("only", style) == style:
            c = dict(c, **{k: v for k, v in x.items() if k not in ("look", "body")}, style=style,
                     body=dict(c.get("body") or {}, **x.get("body", {})), look=dict(c.get("look") or {}, **x.get("look", {})))
            out.append(clean_character(c))
    return out


def character(cid: str = "exploradora", style: str = "plano") -> dict:
    cs = characters(style)
    return copy.deepcopy(next((c for c in cs if c["id"] == cid), cs[0]))
