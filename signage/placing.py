"""SIGNAGE STUDIO · Dónde cae cada elemento del rótulo y qué conviene apartar (sin ventanas). Todo en mm de la lámina de una cara.

- `ink(e)` = la caja de lo que se ve de verdad: de un texto, sus letras (no el hueco en el que se escribe).
- `matters(e, d)` = lo que hay que leer (textos, logotipos, códigos); los fondos y las franjas pueden cruzar una junta sin problema.
- `measures`, `crosses` (juntas), `hits` (cristales, manillas, ruedas…) y `apart` (el empujón más corto que lo deja libre).
- `twin`, `copy_to`, `take_off` = el mismo elemento en otra cara, a la misma distancia del morro y sin invertir las letras.
- `scale` = más grande o más pequeño desde una esquina. Cambian el diseño que se les da; guardar es de quien llama.
"""
from __future__ import annotations

import copy
import math

import graphics_engine as G
import production as PR
from signage import parametric as P
from signage import sheet as SH

GAP_MARGIN = 40.0                       # lo que se deja entre una letra y una junta al apartarla
NAMES = {"text": "el texto", "image": "la imagen", "vector": "el dibujo", "qr": "el código QR"}


def name(e: dict) -> str:
    return (e.get("name") or (e.get("text") or "").split("\n")[0][:28].strip() or SH._kind_name(e)).strip()


def said(e: dict) -> str:
    """Cómo se le llama en una frase: «NORTE» por lo que pone, si no su nombre."""
    t = (e.get("text") or "").split("\n")[0].strip()
    return t[:28] if e.get("type") == "text" and t else name(e)


def ink(e: dict) -> tuple[float, float, float, float]:
    if e.get("type") != "text":
        return SH._el_box(e)
    try:
        r = G.text_outline(e).boundingRect()
    except Exception:  # noqa: BLE001 — una fuente rara: la caja del elemento
        return SH._el_box(e)
    if r.isEmpty():
        return SH._el_box(e)
    a = math.radians(float(e.get("rot", 0) or 0))
    cx, cy, ca, sa = e["w"] / 2, e["h"] / 2, math.cos(a), math.sin(a)
    pts = [(e["x"] + cx + (x - cx) * ca - (y - cy) * sa, e["y"] + cy + (x - cx) * sa + (y - cy) * ca)
           for x in (r.left(), r.right()) for y in (r.top(), r.bottom())]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def movable(d: dict) -> list[dict]:
    return [e for e in SH.art_elements(d) if not e.get("hidden") and not e.get("locked")]


def matters(e: dict, d: dict) -> bool:
    if e.get("hidden"):
        return False
    if e.get("type") in ("text", "qr"):
        return True
    x0, _y0, x1, _y1 = SH._el_box(e)
    return e.get("type") in ("image", "vector", "path") and x1 - x0 < 0.6 * d["w"]


def at(d: dict, x: float, y: float) -> dict | None:
    """Lo de más arriba bajo un punto; primero lo que se lee, para no agarrar siempre el fondo."""
    got = [e for e in reversed(movable(d)) if (b := ink(e))[0] <= x <= b[2] and b[1] <= y <= b[3]]
    return next((e for e in got if matters(e, d)), got[0] if got else None)


# ------------------------------------------------------------------ medidas
def measures(e: dict, d: dict, face: str) -> list[tuple[str, str]]:
    x0, y0, x1, y1 = ink(e)
    first = {"left": ("Desde el morro", x0), "right": ("Desde el morro", d["w"] - x1)}.get(face, ("Desde la izquierda", x0))
    out = [(first[0], f"{first[1]:.0f} mm"), ("Desde el techo" if face != "top" else "Desde el borde de arriba", f"{y0:.0f} mm")]
    if e.get("type") == "text":
        cap = cap_mm(e)
        return out + [("Alto de las letras", f"unos {cap:.0f} mm"), ("Se lee bien hasta", f"unos {reads_to(e):.0f} m")]
    return out + [("Ancho", f"{x1 - x0:.0f} mm"), ("Alto", f"{y1 - y0:.0f} mm")]


def cap_mm(e: dict) -> float:
    """Alto de sus mayúsculas; con tramos de otro tamaño, el más pequeño."""
    k = min([float(r.get("k") or 1) for r in G.text_runs(e)] or [1.0]) if e.get("runs") else 1.0
    return float(e.get("size", 0)) * k * PR.CAP_HEIGHT


def reads_to(e: dict) -> float:
    """Metros hasta los que se lee bien (la regla habitual de rotulación, `production.LETTER_MM_PER_M`)."""
    return cap_mm(e) / PR.LETTER_MM_PER_M


# ------------------------------------------------------------------ juntas y zonas
def _origin(v: dict, face: str) -> tuple[float, float]:
    u0, _v0, _u1, v1 = SH._box(v, face)
    return u0, v1


def gaps(v: dict, face: str) -> list[dict]:
    """Las juntas de una cara en mm de su lámina: {"line", "name", "opens"} (¿se abre una puerta?)."""
    u0, v1 = _origin(v, face)
    out = []
    for g in v.get("gaps") or []:
        if g.get("face") != face or not g.get("line_mm"):
            continue
        ps = [v["panels"].get(i) or {} for i in g.get("between") or ()]
        out.append({"line": [(float(u) - u0, v1 - float(w)) for u, w in g["line_mm"]], **_gap_name(ps)})
    return out


def _short(n: str) -> str:
    n = n.split(" (")[0].lower()
    for tail in (" izquierda", " derecha", " izquierdo", " derecho"):
        n = n.removesuffix(tail)
    return n


def _gap_name(ps: list[dict]) -> dict:
    ns = [_short(p.get("name") or "") for p in ps]
    doors = [n for n in ns if n.startswith(("puerta", "portón", "persiana"))]
    if len(doors) == 2 and doors[0] == doors[1]:
        return {"name": "la junta entre las dos puertas", "opens": True}
    if doors:                                                                  # la que se desliza es la que más corta
        return {"name": "la junta de la " + next((n for n in doors if "corredera" in n), doors[0]) if not doors[0].startswith("portón")
                else "la junta del portón", "opens": True}
    ns = [n for n in ns if n]
    return {"name": f"la junta entre {ns[0]} y {ns[1]}" if len(ns) == 2 else "una junta", "opens": False}


def _cuts(box, line, m: float = 0.0) -> bool:
    """¿La línea pasa por dentro de la caja (menos `m` mm)?"""
    x0, y0, x1, y1 = box[0] + m, box[1] + m, box[2] - m, box[3] - m
    if x0 >= x1 or y0 >= y1:
        return False
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        t0, t1 = 0.0, 1.0
        for a, d, lo, hi in ((ax, bx - ax, x0, x1), (ay, by - ay, y0, y1)):
            if abs(d) < 1e-9:
                if not lo <= a <= hi:
                    break
                continue
            p, q = sorted(((lo - a) / d, (hi - a) / d))
            t0, t1 = max(t0, p), min(t1, q)
        else:
            if t0 < t1:
                return True
    return False


def crosses(d: dict, v: dict, face: str) -> list[tuple[dict, dict]]:
    """[(elemento que se lee, junta que cruza)]."""
    gs = gaps(v, face)
    return [(e, g) for e in SH.art_elements(d) if matters(e, d) for g in gs if _cuts(ink(e), g["line"], 2.0)]


ZONE_SAYS = {"handle": "la manilla", "plate": "la matrícula", "grille": "la rejilla"}


def _zone_name(z: dict) -> str:
    if z["kind"] == "glass":
        return "un cristal"
    if z["kind"] == "obstacle":
        return "una rueda"
    i = f"{z.get('id', '')} {z.get('role', '')}"
    return next((t for k, t in ZONE_SAYS.items() if k in i), "un faro" if "light" in i else "una zona donde no se imprime")


def hits(d: dict, v: dict, face: str) -> list[dict]:
    """Lo que se lee y cae donde no se imprime o no se ve: {"el", "zone", "what", "dm2"}, de más a menos."""
    u0, v1 = _origin(v, face)
    out = []
    for z in v.get("zones") or []:
        if z.get("face") != face or not (z["kind"] in ("glass", "no_print") or z["kind"] == "obstacle" and str(z.get("name", "")).startswith("Rueda")):
            continue
        poly = [(float(u) - u0, v1 - float(w)) for u, w in z["poly_mm"]]
        for e in SH.art_elements(d):
            if matters(e, d) and (a := abs(P.area(P.clip_rect(poly, *ink(e))))) >= SH.HIT_MIN_MM2:
                out.append({"el": e, "zone": z["kind"], "what": _zone_name(z), "dm2": a / 1e4})
    return sorted(out, key=lambda h: -h["dm2"])


def _free(box, v: dict, face: str) -> bool:
    """¿Cabe ahí: dentro de la cara, sin junta y sin pisar cristales ni zonas donde no se imprime?"""
    u0, v1 = _origin(v, face)
    poly = [(float(u) - u0, v1 - float(w)) for u, w in v["faces"][face]["outline_mm"]]
    size = (box[2] - box[0]) * (box[3] - box[1])
    if abs(P.area(P.clip_rect(poly, *box))) < 0.995 * size:
        return False
    if any(_cuts(box, g["line"], -GAP_MARGIN * 0.5) for g in gaps(v, face)):
        return False
    for z in v.get("zones") or []:
        if z.get("face") == face and z["kind"] in ("glass", "no_print"):
            q = [(float(u) - u0, v1 - float(w)) for u, w in z["poly_mm"]]
            if abs(P.area(P.clip_rect(q, *box))) >= SH.HIT_MIN_MM2:
                return False
    return True


def apart(d: dict, v: dict, face: str) -> list[str]:
    """Aparta de las juntas lo que las cruza, con el movimiento más corto: todo junto si se puede (el rótulo no se descompone), si no uno a
    uno. Devuelve los nombres de lo que **no** ha podido."""
    es = list({e["id"]: e for e, _g in crosses(d, v, face)}.values())
    if not es:
        return []
    boxes = {e["id"]: ink(e) for e in es}
    move = _step(es, boxes, v, face)
    left = []
    for e in es:
        m = move or _step([e], boxes, v, face)
        if m is None:
            left.append(said(e))
            continue
        e["x"], e["y"] = e["x"] + m[0], e["y"] + m[1]
    return left


def _step(es, boxes, v, face):
    """El menor (dx, dy) que deja libres a todos, o None."""
    xs, ys = {0.0}, {0.0}
    for e in es:
        b = boxes[e["id"]]
        for g in gaps(v, face):
            for x, y in g["line"]:
                xs |= {x + GAP_MARGIN - b[0], x - GAP_MARGIN - b[2]}
                ys |= {y + GAP_MARGIN - b[1], y - GAP_MARGIN - b[3]}
    moves = sorted([(x, 0.0) for x in xs] + [(0.0, y) for y in ys], key=lambda m: abs(m[0]) + abs(m[1]))
    for m in moves:
        if m != (0.0, 0.0) and all(_free(tuple(q + m[i % 2] for i, q in enumerate(boxes[e["id"]])), v, face) for e in es):
            return m
    return None


# ------------------------------------------------------------------ el mismo elemento en otra cara
def _key(e: dict) -> tuple:
    return e.get("type"), (e.get("text") or "").strip() if e.get("type") == "text" else e.get("path") or name(e)


def twin(e: dict, other: dict | None) -> dict | None:
    return next((x for x in SH.art_elements(other) if _key(x) == _key(e)), None) if other else None


def copy_to(e: dict, src: dict, face: str, other: dict, to: str) -> dict:
    """Lo pone en otra cara: entre los dos lados, a la misma distancia del morro y del techo; en las demás, centrado. Las letras, siempre al
    derecho. Si no cabe, más pequeño."""
    new = copy.deepcopy(e)
    new["id"] = G.new_id()
    b = ink(e)
    if {face, to} == {"left", "right"}:
        if new.get("type") == "text":
            new["align"] = {"left": "right", "right": "left"}.get(new.get("align"), new.get("align"))
        x, y = other["w"] - b[2], b[1]
    else:
        k = min(1.0, 0.8 * other["w"] / max(1.0, b[2] - b[0]), 0.4 * other["h"] / max(1.0, b[3] - b[1]))
        if k < 1:
            _resize(new, k)
        n = ink(new)
        x, y = (other["w"] - (n[2] - n[0])) / 2, min(b[1], other["h"] - (n[3] - n[1]))
    n = ink(new)
    new["x"], new["y"] = new["x"] + x - n[0], new["y"] + y - n[1]
    top = next((i for i, x in enumerate(other["elements"]) if SH.is_template(x)), len(other["elements"]))
    other["elements"].insert(top, new)
    return new


def take_off(e: dict, other: dict) -> bool:
    t = twin(e, other)
    if t is None:
        return False
    other["elements"][:] = [x for x in other["elements"] if x is not t]
    return True


# ------------------------------------------------------------------ tamaño
def _resize(e: dict, k: float) -> None:
    if e.get("type") == "text":
        for key in ("size", "fit_h", "size_max"):
            if e.get(key):
                e[key] = e[key] * k
        e["w"] = e["w"] * k
        e["h"] = G.fit_text(e)["h"]
    else:
        e["w"], e["h"] = e["w"] * k, e["h"] * k


def scale(e: dict, k: float, fixed: tuple[float, float]) -> None:
    """`k` veces su tamaño, con el punto `fixed` de su caja (0…1 en x, y) quieto."""
    a = ink(e)
    k = max(k, 20.0 / max(a[2] - a[0], a[3] - a[1], 1e-6))
    _resize(e, k)
    b = ink(e)
    e["x"] += a[0] + (a[2] - a[0]) * fixed[0] - b[0] - (b[2] - b[0]) * fixed[0]
    e["y"] += a[1] + (a[3] - a[1]) * fixed[1] - b[1] - (b[3] - b[1]) * fixed[1]
