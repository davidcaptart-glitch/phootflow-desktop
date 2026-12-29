"""Desplegar una chapa plegada, sin Qt ni OCCT (D-266). `occt_sheet` la lee del sólido; aquí se abren los pliegues.

Cada pliegue es una franja de ancho `ancho` entre las dos caras que une. Con el factor K (dónde queda la fibra que ni se
estira ni se encoge, desde el interior) ese ancho es su largo: giro × (radio interior + K × espesor). También se puede dar el
descuento que use el taller, u otro radio interior: entonces las alas encogen o crecen para que la pieza doblada mida lo mismo
por fuera. El resto es exacto: las caras se giran y se ponen en su sitio sin tocarlas.

`unfold` devuelve el croquis en mm (`sketch2d`, capas CORTE, PLIEGUE_ARRIBA y PLIEGUE_ABAJO), la lista de pliegues y los avisos.
Un aviso con `stop` quiere decir que ese desplegado no vale para cortar.
"""
from __future__ import annotations

import math
from collections import defaultdict

from sketch2d import geom as GE
from sketch2d import intersect as IN
from sketch2d import model as M
from sketch2d import profile as PF
from sketch2d import vector_bridge as VB

K = 0.44                                          # punto de partida orientativo: lo decide el material, el útil y el taller
K_MAX = 0.5                                       # la fibra neutra no pasa del centro de la chapa
CUT, UP, DOWN = "CORTE", "PLIEGUE_ARRIBA", "PLIEGUE_ABAJO"
JOIN = 1e-4                                       # mm: lo que pueden separarse dos caras que se tocan
ODD = {"cone": "un pliegue cónico", "torus": "una zona embutida", "sphere": "una zona embutida", "other": "una superficie de forma libre",
       "cylinder": "un canto redondeado", "plane": "un escalón de otro espesor", "sharp": "un pliegue sin radio"}


def read(engine, plan: dict, body: str = "", progress=None, cancel=None) -> dict:
    """La chapa de una pieza de FORMS (`plan` = `doc.plan(…)`). `ValueError` si no es una chapa."""
    from .engine import EngineError
    try:
        return engine.call("sheet", {**plan, "body": body}, 120, progress, cancel)
    except EngineError as e:
        if e.code != "failed":
            raise
        raise ValueError(e.detail.removeprefix("ValueError: ")) from None


def unfold_in(engine, sheet: dict, rule: dict | None = None, bends: dict | None = None, side: int = 0, but: int = 0, seconds: float = 20,
              cancel=None) -> dict:
    """`unfold` en el proceso del motor: pasado su plazo o con `cancel` se para de verdad y se dice; nadie espera sin fin."""
    from .engine import EngineError
    try:
        return engine.call("unfold", {"sheet": sheet, "rule": rule, "bends": bends, "side": side, "but": but}, seconds, None, cancel)
    except EngineError as e:
        if e.code == "timeout":
            raise ValueError(f"Este desplegado tarda más de {num(seconds)} segundos y se ha parado") from None
        if e.code != "failed":
            raise
        raise ValueError(e.detail.removeprefix("ValueError: ")) from None


def num(v: float, dec: int = 2) -> str:
    return f"{v:.{dec}f}".rstrip("0").rstrip(".").replace(".", ",") or "0"


def width(angle: float, r: float, t: float, rule: dict) -> float:
    """El ancho de la franja de un pliegue. `rule` = {k} o {bd} (descuento en mm) y, si se quiere, `r` (otro radio interior)."""
    half = math.tan(angle / 2) if angle < math.pi - 1e-6 else None
    new = float(rule.get("r") or r)
    if (new != r or rule.get("bd") is not None) and half is None:
        raise ValueError("En un pliegue de 180° o más solo se puede usar el factor K, con el radio que trae la pieza")
    if new <= 0:
        raise ValueError("El radio tiene que ser mayor que cero")
    if rule.get("bd") is not None:
        return 2 * (r + t) * half - float(rule["bd"])
    k = float(rule.get("k", K))
    if not 0 < k <= K_MAX:
        raise ValueError(f"El factor K tiene que ser más de 0 y como mucho {K_MAX:g}".replace(".", ","))
    return angle * (new + k * t) - (2 * (new - r) * half if half is not None else 0.0)


def profile(path: list, t: float) -> dict:
    """El canto de una chapa plegada como croquis cerrado, para darle largo con «Dar volumen». `path` = largos rectos y
    pliegues (grados, radio interior) alternos: [46, (90, 2), 26]; grados > 0 = hacia arriba. Los largos son los rectos."""
    low, top = _bands(path, t)
    (p0, _), (q0, _), (_, p1), (_, q1) = (_tips(e) for e in (low[0], top[0], low[-1], top[-1]))
    return _sketch([*low, *top, {"type": "line", "a": p0, "b": q0}, {"type": "line", "a": p1, "b": q1}], None)


def _bands(path: list, t: float) -> tuple[list, list]:
    """Las dos caras del canto, tramo a tramo, desde (0, 0) hacia +x: la de abajo y la de arriba."""
    x = y = a = 0.0
    low, top = [], []                                          # el lado de abajo y el de arriba, en el mismo orden
    for s in path:
        c, d = math.cos(a), math.sin(a)
        if isinstance(s, (int, float)):
            if s <= 0:
                raise ValueError("Cada tramo recto tiene que medir algo")
            p, x, y = (x, y), x + s * c, y + s * d
            low.append({"type": "line", "a": p, "b": (x, y)})
            top.append({"type": "line", "a": (p[0] - t * d, p[1] + t * c), "b": (x - t * d, y + t * c)})
            continue
        g, r = math.radians(s[0]), float(s[1])
        if not 0 < abs(g) < 2 * math.pi or r <= 0:
            raise ValueError("Un pliegue necesita un ángulo y un radio interior")
        up = g > 0
        big = r + t if up else -r                              # del borde de abajo al centro del giro
        o = (x - big * d, y + big * c)
        a0 = a - math.pi / 2 if up else a + math.pi / 2
        low.append({"type": "arc", "c": o, "r": r + t if up else r, "a0": a0, "sweep": g})
        top.append({"type": "arc", "c": o, "r": r if up else r + t, "a0": a0, "sweep": g})
        a += g
        x, y = o[0] + big * math.sin(a), o[1] - big * math.cos(a)
    if not low:
        raise ValueError("Falta el perfil")
    return low, top


def chain(sk: dict, pick=None) -> list[tuple]:
    """Las líneas rectas de un croquis resuelto, en fila: [(id, de, a)]. `ValueError` si no van seguidas de punta a punta."""
    have = {e["id"]: e for e in sk["entities"]}
    if pick and any(k not in have for k in pick):
        e = ValueError("Una línea del perfil ya no existe")
        e.code = "lost"
        raise e
    es = [have[k] for k in pick] if pick else [e for e in sk["entities"] if e["type"] != "point" and not e.get("construction")]
    if not es:
        raise ValueError("El croquis no tiene ninguna línea")
    if any(e["type"] != "line" for e in es):
        raise ValueError("El perfil de la chapa se dibuja con líneas rectas: las esquinas las redondea ella")
    left = [(e["id"], M.xy(sk, e["a"]), M.xy(sk, e["b"])) for e in es]
    near = lambda p, q: math.dist(p, q) < 1e-5  # noqa: E731
    count = lambda p: sum(near(p, q) for x in left for q in x[1:])  # noqa: E731
    if any(count(p) > 2 for x in left for p in x[1:]):
        raise ValueError("El perfil se ramifica: una chapa va por un solo camino")
    free = [(i, k) for i, x in enumerate(left) for k in (1, 2) if count(x[k]) == 1]
    if not free:
        raise ValueError("El perfil está cerrado: deja una esquina abierta, por donde se juntan los bordes")
    if len(free) > 2:
        raise ValueError("El perfil está partido: hay líneas que no se tocan")
    i, k = free[0]
    out = []
    while i is not None:
        e, a, b = left.pop(i)
        out.append((e, a, b) if k == 1 else (e, b, a))
        i, k = next(((j, m) for j, x in enumerate(left) for m in (1, 2) if near(x[m], out[-1][2])), (None, 1))
    return out


def fold_loop(way: list[tuple], t: float, r: float) -> list[dict]:
    """El canto de una chapa que sigue unas líneas dibujadas (`chain`), con sus esquinas dobladas a `r` mm de radio interior. La línea es una de
    sus caras, hasta donde se cruzarían; la chapa queda a su izquierda. Cada cara se llama como su línea: `.a` la dibujada, `.b` la otra."""
    turns, cuts = [], [0.0]
    for (_, a, b), (_, _, c) in zip(way, way[1:]):
        g = (math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]) + math.pi) % (2 * math.pi) - math.pi
        if abs(abs(g) - math.pi) < 1e-6:
            raise ValueError("El perfil vuelve sobre sí mismo: una chapa no se dobla del todo en una esquina")
        turns.append(0.0 if abs(g) < 1e-9 else g)
        cuts.append(0.0 if not turns[-1] else (r + t if g > 0 else r) * math.tan(abs(g) / 2))
    cuts.append(0.0)
    path, names = [], []
    for i, (e, a, b) in enumerate(way):
        s = math.dist(a, b) - cuts[i] - cuts[i + 1]
        if s < 1e-3:
            raise ValueError(f"En el tramo de {num(math.dist(a, b))} mm no caben sus pliegues: tiene que medir más de {num(cuts[i] + cuts[i + 1])} mm, o el radio ser menor")
        path.append(s)
        names.append(e)
        if i < len(turns) and turns[i]:
            path.append((math.degrees(turns[i]), r))
            names.append(f"{e}.{way[i + 1][0]}")
    low, top = _bands(path, t)
    (_, o, z) = way[0]
    c, d = ((z[k] - o[k]) / math.dist(o, z) for k in (0, 1))
    at = lambda p: (o[0] + c * p[0] - d * p[1], o[1] + d * p[0] + c * p[1])  # noqa: E731
    out = []

    def put(e, name, fwd):
        a, b = _tips(e)
        if e["type"] == "line":
            a, b = (a, b) if fwd else (b, a)
            out.append({"id": name, "fwd": True, "kind": "line", "a": at(a), "b": at(b)})
            return
        ccw = e["sweep"] > 0                                   # el motor los quiere siempre antihorarios
        out.append({"id": name, "fwd": ccw == fwd, "kind": "circle", "c": at(e["c"]), "r": e["r"], "a": at(a if ccw else b), "b": at(b if ccw else a)})
    for e, n in zip(low, names):
        put(e, n + ".a", True)
    put({"type": "line", "a": _tips(low[-1])[1], "b": _tips(top[-1])[1]}, "end", True)
    for e, n in zip(reversed(top), reversed(names)):
        put(e, n + ".b", False)
    put({"type": "line", "a": _tips(top[0])[0], "b": _tips(low[0])[0]}, "start", True)
    return out

def flange_loop(angle: float, r: float, length: float, t: float) -> list[dict]:
    """El canto de una pestaña con su pliegue, saliendo hacia +x desde el canto de la chapa (x = 0, y de 0 a t) y subiendo.
    `length` = por fuera, hasta donde se cruzarían las dos caras de fuera (con más de 90°, hasta el borde del pliegue)."""
    g = math.radians(angle)
    s = length - (r + t) * math.tan(min(g, math.pi / 2) / 2)
    if s < 1e-3:
        raise ValueError(f"La pestaña es más corta que su pliegue: mide como poco {num(length - s)} mm")
    c, R = (0.0, r + t), r + t
    out, inn = ((c[0] + k * math.sin(g), c[1] - k * math.cos(g)) for k in (R, r))
    tip, top = ((p[0] + s * math.cos(g), p[1] + s * math.sin(g)) for p in (out, inn))
    return [{"id": "bend_out", "fwd": True, "kind": "circle", "c": c, "r": R, "a": (0.0, 0.0), "b": out},
            {"id": "out", "fwd": True, "kind": "line", "a": out, "b": tip}, {"id": "tip", "fwd": True, "kind": "line", "a": tip, "b": top},
            {"id": "in", "fwd": True, "kind": "line", "a": top, "b": inn},
            {"id": "bend_in", "fwd": False, "kind": "circle", "c": c, "r": r, "a": (0.0, t), "b": inn},
            {"id": "root", "fwd": True, "kind": "line", "a": (0.0, t), "b": (0.0, 0.0)}]


# ---------------------------------------------------------------------------------------------- giros en el plano
def _move(a, b, p, q) -> list:
    """El giro y desplazamiento que lleva a→p y la dirección a→b a la de p→q."""
    u = math.atan2(q[1] - p[1], q[0] - p[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
    c, s = math.cos(u), math.sin(u)
    return [c, s, -s, c, p[0] - c * a[0] + s * a[1], p[1] - s * a[0] - c * a[1]]


def _local(e: dict, w: float | None) -> dict:
    """Una arista en mm de su cara abierta; `w` = ancho de la franja si es un pliegue."""
    if w is None:
        return e
    if e["type"] == "line":
        return {"type": "line", "a": [e["a"][0] * w, e["a"][1]], "b": [e["b"][0] * w, e["b"][1]]}
    pts = [[f * w, z] for f, z in e["pts"]]
    from sketch2d.spline import spline_through
    return {**spline_through(pts), "near": True}


def _join_lines(lines: list[dict]) -> list[dict]:
    """Une las rectas que siguen una a otra: el borde de una chapa abierta es una sola línea aunque cruce un pliegue."""
    ends = defaultdict(list)

    def key(p):
        return round(p[0] / JOIN), round(p[1] / JOIN)

    def spots(p):
        x, y = key(p)
        return [(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    for e in lines:
        for p in _tips(e):
            ends[key(p)].append((e, p))
    alive = {id(e): e for e in lines}

    def others(e, p):
        return [x for k in spots(p) for x, q in ends.get(k, ()) if x is not e and id(x) in alive and math.dist(p, q) <= JOIN]
    for e in list(lines):
        if e["type"] != "line" or id(e) not in alive:
            continue
        for side in ("a", "b"):
            while True:
                got = others(e, e[side])
                if len(got) != 1 or got[0]["type"] != "line":
                    break
                o = got[0]
                far = o["b"] if math.dist(o["a"], e[side]) <= JOIN else o["a"]
                keep = e["b" if side == "a" else "a"]
                d1, d2 = (e[side][0] - keep[0], e[side][1] - keep[1]), (far[0] - e[side][0], far[1] - e[side][1])
                n = math.hypot(*d1) * math.hypot(*d2)
                if n == 0 or d1[0] * d2[0] + d1[1] * d2[1] <= 0 or abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-7 * n:
                    break
                del alive[id(o)]
                e[side] = far
                ends[key(far)].append((e, far))
    return list(alive.values())


def _tips(e: dict) -> list:
    t = e["type"]
    if t == "line":
        return [e["a"], e["b"]]
    if t == "arc":
        return [[e["c"][0] + e["r"] * math.cos(u), e["c"][1] + e["r"] * math.sin(u)] for u in (e["a0"], e["a0"] + e["sweep"])]
    if t == "bspline":
        return [e["poles"][0], e["poles"][-1]]
    return []


def _weld(ents: list[dict]) -> None:
    """Hace el mismo punto de los extremos que solo se separan por el redondeo del archivo."""
    grid: dict[tuple, list] = {}
    for e in ents:
        for k, p in ((("a", e["a"]), ("b", e["b"])) if e["type"] == "line" else ((0, e["poles"][0]), (-1, e["poles"][-1])) if e["type"] == "bspline"
                     else ((None, p) for p in _tips(e))):
            x, y = round(p[0] / JOIN), round(p[1] / JOIN)
            hit = next((q for i in (-1, 0, 1) for j in (-1, 0, 1) for q in grid.get((x + i, y + j), ()) if math.dist(p, q) <= JOIN), None)
            if hit is None:
                grid.setdefault((x, y), []).append(list(p))
            elif e["type"] == "line":
                e[k] = list(hit)
            elif e["type"] == "bspline":
                e["poles"][k] = list(hit)


def inside(sheet: dict) -> int:
    """La piel de dentro: la que ve más pliegues hacia ella."""
    up = [sum((1 if f["hollow"] else -1) * f["area"] / (f["r"] * f["angle"]) for f in s["faces"] if f["kind"] == "cylinder") for s in sheet["skins"]]
    return int(len(up) > 1 and up[1] > up[0] + 1e-6)


def numbers(sheet: dict) -> dict:
    """{cara: n} de las dos pieles: un pliegue tiene el mismo número por dentro y por fuera, y aunque lo parta una ventana."""
    t, out, heads = sheet["t"], {}, []
    first = inside(sheet)
    for k in dict.fromkeys((first, *range(len(sheet["skins"])))):
        for f in sheet["skins"][k]["faces"]:
            if f["kind"] != "cylinder":
                continue
            r, turn = f["r"] - (0 if f["hollow"] else t), f["hollow"] == (k == first)
            n = next((n for n, g, gr, gt in heads if gt == turn and abs(gr - r) <= JOIN + 0.01 * t and _same_axis(g, f)), 0)
            if not n:
                n = len(heads) + 1
                heads.append((n, f, r, turn))
            out[f["face"]] = n
    return out


def folds(sheet: dict) -> dict:
    """{n: (grados, radio interior)}: para saber si un ajuste guardado sigue siendo de ese pliegue."""
    out = {}
    for f in (f for s in sheet["skins"] for f in s["faces"] if f["kind"] == "cylinder"):
        out.setdefault(numbers(sheet)[f["face"]], (round(math.degrees(f["angle"]), 3), round(f["r"] - (0 if f["hollow"] else sheet["t"]), 3)))
    return out


def unfold(sheet: dict, rule: dict | None = None, bends: dict | None = None, side: int = 0, but: int = 0) -> dict:
    """`rule` = {k | bd, r?} para todos los pliegues; `bends` = {n.º: regla} para alguno; `side` = la piel que se ve (0 o 1).
    `but` = además, `plain`: el tamaño si ese pliegue fuera como los demás. Cada aviso dice dónde: `at3` en la pieza, `at2` y `line2` en el dibujo.
    → {sketch, t, size, area, holes, bends: [{n, angle, dir, r, k, width, deduction, line, line3, own}], notes: [{code, text, stop, …}], exact}"""
    skin, t = sheet["skins"][side], sheet["t"]
    rule, bends = rule or {}, {int(k): v for k, v in (bends or {}).items()}
    faces = {f["face"]: f for f in skin["faces"]}
    notes: list[dict] = []

    def note(code, text, stop=False, **kw):
        notes.append({"code": code, "text": text, "stop": stop, **kw})
    # --- los pliegues, numerados por su sitio en la cadena
    info, w, names = {}, {}, numbers(sheet)
    for f in skin["faces"]:
        if f["kind"] != "cylinder":
            continue
        n = names[f["face"]]
        r = f["r"] if f["hollow"] else f["r"] - t
        if f["closed"] or f["angle"] > 2 * math.pi - 1e-3:
            raise ValueError("Es un tubo cerrado: no se abre sin decir por dónde se corta")
        own = {**rule, **bends.get(n, {})}
        if "k" in bends.get(n, {}):
            own.pop("bd", None)
        w[f["face"]] = b = width(f["angle"], r, t, own)
        if b <= 0:
            raise ValueError(f"En el pliegue {n} el descuento es mayor que el propio pliegue")
        half = math.tan(f["angle"] / 2) if f["angle"] < math.pi - 1e-6 else None
        info[f["face"]] = {"n": n, "angle": math.degrees(f["angle"]), "dir": "up" if f["hollow"] else "down", "r": float(own.get("r") or r),
                           "k": None if own.get("bd") is not None else float(own.get("k", K)), "width": b,
                           "deduction": None if half is None else 2 * (r + t) * half - b, "own": n in bends}
    # --- cada cara en su sitio
    near = defaultdict(list)
    for x in skin["links"]:
        a, b = x["a"], x["b"]
        ea, eb = _local(x["ea"], w.get(a)), _local(x["eb"], w.get(b))
        if ea["type"] != "line" or eb["type"] != "line":
            note("joint", "Dos caras se unen por una curva: ahí no hay un pliegue recto", True, at3=[x["at"]])
            continue
        near[a].append((b, ea, eb, x["at"]))
        near[b].append((a, eb, ea, x["at"]))
    first = skin["faces"][0]["face"]
    put, order = {first: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]}, [first]
    ring = False
    for i in order:
        for j, ei, ej, at in near[i]:
            p, q = VB.ap(put[i], ei["a"]), VB.ap(put[i], ei["b"])
            a, b = ej["a"], ej["b"]                         # la misma arista del sólido, recorrida igual por las dos
            if j not in put:
                put[j] = _move(a, b, p, q)
                order.append(j)
            elif max(math.dist(VB.ap(put[j], a), p), math.dist(VB.ap(put[j], b), q)) > 1e-2 and not ring:
                ring = True
                note("ring", "Las caras cierran una vuelta: no se abre sin decir por dónde se corta", True, at3=[at], raw=[_half(p, q)])
    # --- el dibujo, con el borde más largo en horizontal
    out, slanted, curved = [], [], []
    for i, m in put.items():
        for e in faces[i]["edges"]:
            g = VB.transform({k: v for k, v in _local(e, w.get(i)).items() if k not in ("square", "wall", "at")}, m)
            near_cut = g.pop("near", False)                    # un corte curvo en un pliegue ya se avisa como tal
            if near_cut or not e["square"]:
                (curved if near_cut else slanted).append((e["at"], _on(g)))
            out.append(g)
    long = max((e for e in out if e["type"] == "line"), key=lambda e: math.dist(e["a"], e["b"]), default=None)
    turn = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    if long:
        a, b = sorted((long["a"], long["b"]))
        turn = _move(a, b, (0, 0), (1, 0))
    out = [VB.transform(e, turn) for e in out]
    _weld(out)
    out = _join_lines(out)
    probe = _sketch(out)
    box = GE.bbox(probe)
    if box is None:
        raise ValueError("La chapa no tiene contorno")
    shift = [1.0, 0.0, 0.0, 1.0, -box[0], -box[1]]
    set_ = VB.mul(shift, turn)

    def flat_pts(ps):
        return [list(VB.ap(set_, p)) for p in ps]
    for x in notes:
        if "raw" in x:
            x["at2"] = flat_pts(x.pop("raw"))
    out = [VB.transform(e, shift) for e in out]
    sk = _sketch(out)
    # --- líneas de pliegue: el centro de cada franja, por donde haya chapa
    table = {b["n"]: {**b, "line": [], "line3": []} for b in info.values()}
    for i, b in info.items():
        if i not in put:
            continue
        b = table[b["n"]]
        m = VB.mul(shift, VB.mul(turn, put[i]))
        (o, d), r = faces[i]["axis"], faces[i]["r"]
        for z0, z1 in _middle(faces[i], near[i], w[i]):
            b["line3"].append([[x + z * y + r * m3 for x, y, m3 in zip(o, d, faces[i]["mid"])] for z in (z0, z1)])
            p, q = VB.ap(m, (w[i] / 2, z0)), VB.ap(m, (w[i] / 2, z1))
            b["line"].append([list(p), list(q)])
            VB.add_inline(sk, {"type": "line", "a": p, "b": q, "layer": UP if b["dir"] == "up" else DOWN})
    # --- comprobaciones
    flat = sum(f["area"] * (w[f["face"]] / (f["r"] * f["angle"]) if f["face"] in w else 1) for f in skin["faces"] if f["face"] in put)
    solid = sum(f["area"] * t * ((f["r"] + (t / 2 if f["hollow"] else -t / 2)) / f["r"] if f["face"] in w else 1) for f in skin["faces"])
    seen = set()
    for o in [*skin["odd"], *sheet["odd"]]:
        if o["face"] not in seen:
            seen.add(o["face"])
            where = {}
            if o.get("on") in put:
                e = VB.transform(_local({k: v for k, v in o["edge"].items() if k in ("type", "a", "b", "c", "r", "a0", "sweep", "pts", "degree", "poles", "knots", "weights")},
                                        w.get(o["on"])), put[o["on"]])
                where = {"at2": flat_pts([_on(e)]), **({"line2": flat_pts([e["a"], e["b"]])} if e["type"] == "line" else {})}
            note("odd", f"Hay {ODD.get(o['kind'], ODD['other'])}: esa parte no se despliega", True, kind=o["kind"], at3=[o["at"]], **where)
    pr = PF.profiles(_sketch(out))
    cross = [x for x in pr.issues if x.kind == "cross"]
    shape = PF.region_area(pr, pr.regions[0]) if len(pr.regions) == 1 and not pr.issues else None
    if cross or (not pr.issues and len(pr.regions) != 1) or (shape is not None and abs(shape - flat) > 1e-3 * flat):
        note("overlap", "Al abrirse, unas partes caen encima de otras: no sale de una sola chapa", True, at2=[list(x.p) for x in cross])
    elif pr.issues:
        note("open", "El contorno no cierra", True, at2=[list(x.p) for x in pr.issues])
    if slanted:
        s = "Hay un borde biselado o avellanado" if len(slanted) == 1 else f"Hay {len(slanted)} bordes biselados o avellanados"
        note("slanted", s + ": el dibujo lleva el de la cara que se ve", count=len(slanted), at3=[a for a, _ in slanted], at2=flat_pts(p for _, p in slanted))
    if curved:
        note("curved", "Hay cortes curvos dentro de un pliegue: al doblar se deforman, son aproximados", count=len(curved), at3=[a for a, _ in curved], at2=flat_pts(p for _, p in curved))
    if not any(x["stop"] for x in notes) and not slanted and not curved and abs(solid - sheet["volume"]) > 1e-3 * sheet["volume"]:
        note("volume", "La pieza no pesa lo que esta chapa: hay algo de otro espesor que el desplegado no enseña", True, off=sheet["volume"] / solid - 1)
    if math.sqrt(max(flat, 0.0)) < 4 * t:
        note("thick", "Es muy gruesa para su tamaño: parece más un bloque que una chapa")
    plain = {}
    if but in bends:
        plain["plain"] = unfold(sheet, rule, {n: v for n, v in bends.items() if n != but}, side)["size"]
    return {**plain, "places": {str(i): VB.mul(shift, VB.mul(turn, m)) for i, m in put.items()}, "holes": sum(len(r.holes) for r in pr.regions), "side": side, "sketch": sk, "t": t, "size": [box[2] - box[0], box[3] - box[1]], "area": flat, "bends": [table[n] for n in sorted(table)],
            "notes": notes, "ok": not any(x["stop"] for x in notes), "exact": not notes}


def _half(p, q) -> list:
    return [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]


def _on(e: dict) -> list:
    """Un punto de en medio de una curva, para señalarla."""
    if e["type"] in ("circle", "arc"):
        u = e.get("a0", 0.0) + e.get("sweep", 0.0) / 2
        return [e["c"][0] + e["r"] * math.cos(u), e["c"][1] + e["r"] * math.sin(u)]
    sk = _sketch([{k: v for k, v in e.items() if k not in ("near", "at", "square", "wall")}], None)
    c = GE.curve(sk, M.curves(sk)[0])
    return list(c.point((c.t0 + c.t1) / 2))


def _same_axis(a: dict, b: dict) -> bool:
    if abs(a["angle"] - b["angle"]) > 1e-4:
        return False
    (o, d), (p, e) = a["axis"], b["axis"]
    w = [x - y for x, y in zip(p, o)]
    h = sum(x * y for x, y in zip(w, d))
    return abs(sum(x * y for x, y in zip(d, e))) > 1 - 1e-8 and math.dist(w, [h * x for x in d]) < 1e-3


def _sketch(ents: list[dict], layer: str | None = CUT) -> dict:
    sk = M.new_sketch()
    ix = VB.PointIndex(sk)
    for e in ents:
        VB.add_inline(sk, {**({"layer": layer} if layer else {}), **e}, False, ix)
    return sk


def _middle(face: dict, links: list, w: float) -> list:
    """Los tramos con chapa por el centro del pliegue: [(z0, z1)]."""
    ents = [_local(e, w) for e in face["edges"]] + [ei for _, ei, _, _ in links]
    sk = _sketch([{k: v for k, v in e.items() if k in ("type", "a", "b", "degree", "poles", "knots", "weights")} for e in ents])
    lo, hi = (f(p[1] for e in ents for p in _tips(e)) for f in (min, max))
    line = GE.Line((w / 2, lo - 1), (w / 2, hi + 1))
    zs = sorted(h.p[1] for e in M.curves(sk) for h in IN.intersect(line, GE.curve(sk, e)))
    cut = []
    for z in zs:
        if not cut or z - cut[-1] > JOIN:
            cut.append(z)
    return [(a, b) for a, b in zip(cut[::2], cut[1::2])]
