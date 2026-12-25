"""Planchas (gang sheets) de DTF PRODUCTION (sin Qt). Diseño en docs/dtf_production_auditoria.md §4 y §5.

Una plancha es un trozo de film: ancho fijo (el del rollo) y largo fijo o que **crece** con lo colocado. Todo en mm;
los píxeles solo aparecen al pintar y al exportar. Cada elemento es una copia de un diseño del trabajo, con su
posición (esquina superior izquierda de su caja), un giro extra de 0/90/180/270 sobre el del diseño y un candado.

Colocación automática (`auto_layout`): *strip packing*, problema NP-difícil, así que es una **propuesta**: cajas
de los diseños + separación, MaxRects (abajo primero, desempate Best Short Side Fit) con giros de 90° si se permiten y varias ordenaciones;
se queda con la que deja el film más corto. Los elementos con candado no se mueven y son obstáculos. Nunca se
presenta como «óptima». El encaje por la forma real llegará en una fase aparte, después de medirlo.
"""
from __future__ import annotations

import copy
import math
import re
import time
import uuid

DEFAULT = {"name": "Plancha", "width_mm": 600.0, "length_mm": None, "max_length_mm": 10000.0, "margin_mm": 5.0,
           "gap_mm": 3.0, "rotate": True}
# Punto de partida editable: el ancho del rollo, los márgenes y la separación dependen de la impresora y del corte.
LIMITS = {"width_mm": (20.0, 3000.0), "length_mm": (20.0, 100000.0), "max_length_mm": (20.0, 100000.0),
          "margin_mm": (0.0, 100.0), "gap_mm": (0.0, 100.0)}
EPS = 1e-6
TOL = 0.002          # mm: las posiciones se guardan con 3 decimales; dos piezas a la separación justa no chocan


def new_id(prefix: str = "s") -> str:
    return prefix + uuid.uuid4().hex[:10]


def _f(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return d if not math.isfinite(v) else min(max(v, lo), hi)


def clean_item(it) -> dict | None:
    if not isinstance(it, dict) or not isinstance(it.get("design"), str):
        return None
    rot = int(_f(it.get("rot"), 0, 0, 270)) // 90 * 90
    iid = it.get("id") if isinstance(it.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{2,40}", it["id"]) \
        else new_id("i")
    return {"id": iid, "design": it["design"], "x": round(_f(it.get("x"), 0.0, -1e5, 1e5), 3),
            "y": round(_f(it.get("y"), 0.0, -1e5, 1e5), 3), "rot": rot, "locked": bool(it.get("locked", False))}


def clean(s) -> dict | None:
    """Sanea una plancha leída de disco (None si no lo es)."""
    if not isinstance(s, dict):
        return None
    out = copy.deepcopy(DEFAULT)
    out["id"] = s.get("id") if isinstance(s.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{2,40}", s["id"]) \
        else new_id()
    out["name"] = str(s.get("name") or DEFAULT["name"])[:80]
    for k in ("width_mm", "max_length_mm", "margin_mm", "gap_mm"):
        out[k] = _f(s.get(k), DEFAULT[k], *LIMITS[k])
    out["length_mm"] = None if s.get("length_mm") in (None, "", 0) else _f(s.get("length_mm"), None,
                                                                          *LIMITS["length_mm"])
    out["rotate"] = bool(s.get("rotate", True))
    out["created"] = _f(s.get("created"), time.time(), 0, 1e12)
    items, seen = [], set()
    for it in s.get("items") or []:
        it = clean_item(it)
        if it and it["id"] not in seen:
            seen.add(it["id"])
            items.append(it)
    out["items"] = items
    return out


def new_sheet(name: str = "Plancha 1", **kw) -> dict:
    return clean(dict(DEFAULT, name=name, id=new_id(), **kw))


# ------------------------------------------------------------------ geometría
def design_box(design: dict, rot: int = 0) -> tuple[float, float] | None:
    """(ancho, alto) en mm de la caja del diseño en la plancha: su tamaño con su giro y el del elemento."""
    size = design.get("size_mm")
    if not size:
        return None
    turns = ((design.get("rotation", 0) + rot) // 90) % 2
    return (size[1], size[0]) if turns else (size[0], size[1])


def place_points(pts, size: tuple, rot: int, mirror: bool, x: float, y: float) -> list[tuple[float, float]]:
    """Puntos en mm del diseño (su caja `size` sin girar, y hacia abajo) → mm de la plancha, con su espejo (primero) y su
    giro en el sentido de las agujas. (x, y) = esquina de su caja ya girada. Es la única cuenta de colocación: la usan
    el corte y la exportación."""
    w, h = float(size[0]), float(size[1])
    out = []
    for px, py in pts:
        if mirror:
            px = w - px
        qx, qy = {0: (px, py), 90: (h - py, px), 180: (w - px, h - py), 270: (py, w - px)}[rot % 360]
        out.append((qx + x, qy + y))
    return out


def rects(sheet: dict, designs: dict) -> dict:
    """{id de elemento: (x, y, w, h)} de los elementos cuyo diseño tiene tamaño."""
    out = {}
    for it in sheet["items"]:
        d = designs.get(it["design"])
        box = design_box(d, it["rot"]) if d else None
        if box:
            out[it["id"]] = (it["x"], it["y"], box[0], box[1])
    return out


def used_length(sheet: dict, designs: dict) -> float:
    """Largo de film que se gasta: fijo, o hasta lo colocado más abajo más el margen."""
    if sheet["length_mm"]:
        return sheet["length_mm"]
    r = rects(sheet, designs)
    bottom = max((y + h for x, y, w, h in r.values()), default=0.0)
    return max(bottom + sheet["margin_mm"], 2 * sheet["margin_mm"])


def printable(sheet: dict, length: float | None = None) -> tuple[float, float, float, float]:
    """Zona imprimible (x0, y0, x1, y1) en mm: la plancha menos los márgenes."""
    m = sheet["margin_mm"]
    L = length if length is not None else (sheet["length_mm"] or sheet["max_length_mm"])
    return (m, m, sheet["width_mm"] - m, L - m)


def _overlap(a, b, gap: float) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + gap - TOL and bx < ax + aw + gap - TOL and ay < by + bh + gap - TOL and \
        by < ay + ah + gap - TOL


def conflicts(sheet: dict, designs: dict) -> dict:
    """Problemas de colocación: {"overlap": [(a, b)…] (se tocan o están a menos de la separación),
    "outside": [ids fuera de la zona imprimible], "no_size": [ids sin tamaño]}."""
    r = rects(sheet, designs)
    x0, y0, x1, y1 = printable(sheet)
    out = {"overlap": [], "outside": [], "no_size": [it["id"] for it in sheet["items"] if it["id"] not in r]}
    ids = list(r)
    for i, a in enumerate(ids):
        ax, ay, aw, ah = r[a]
        if ax < x0 - TOL or ay < y0 - TOL or ax + aw > x1 + TOL or ay + ah > y1 + TOL:
            out["outside"].append(a)
        for b in ids[i + 1:]:
            if _overlap(r[a], r[b], sheet["gap_mm"]):
                out["overlap"].append((a, b))
    return out


# ------------------------------------------------------------------ cuántas copias faltan
def placed_counts(doc: dict) -> dict:
    """{id de diseño: copias colocadas en todas las planchas}."""
    out: dict = {}
    for s in doc.get("sheets", []):
        for it in s["items"]:
            out[it["design"]] = out.get(it["design"], 0) + 1
    return out


def missing(doc: dict) -> dict:
    """{id de diseño: copias que faltan por colocar} (solo los que tienen tamaño)."""
    pc = placed_counts(doc)
    return {d["id"]: d["qty"] - pc.get(d["id"], 0) for d in doc["designs"]
            if d.get("size_mm") and d["qty"] > pc.get(d["id"], 0)}


# ------------------------------------------------------------------ MaxRects
class MaxRects:
    """Rectángulos libres de una franja de ancho fijo. Elige el hueco que deja el borde inferior más arriba (el film
    más corto) y desempata con Best Short Side Fit y lo más a la izquierda."""

    def __init__(self, x0: float, y0: float, w: float, h: float):
        self.free = [(x0, y0, w, h)]

    def find(self, w: float, h: float, rotate: bool):
        best = None
        for fx, fy, fw, fh in self.free:
            for rw, rh, r in ((w, h, False), (h, w, True)) if rotate and abs(w - h) > EPS else ((w, h, False),):
                if rw <= fw + EPS and rh <= fh + EPS:
                    key = (fy + rh, min(fw - rw, fh - rh), fx)
                    if best is None or key < best[0]:
                        best = (key, fx, fy, rw, rh, r)
        return best

    def place(self, x: float, y: float, w: float, h: float) -> None:
        new = []
        for f in self.free:
            if not (x < f[0] + f[2] - EPS and f[0] < x + w - EPS and y < f[1] + f[3] - EPS and f[1] < y + h - EPS):
                new.append(f)
                continue
            fx, fy, fw, fh = f
            if x > fx + EPS:
                new.append((fx, fy, x - fx, fh))
            if x + w < fx + fw - EPS:
                new.append((x + w, fy, fx + fw - x - w, fh))
            if y > fy + EPS:
                new.append((fx, fy, fw, y - fy))
            if y + h < fy + fh - EPS:
                new.append((fx, y + h, fw, fy + fh - y - h))
        # quitar los contenidos en otros
        new = [a for i, a in enumerate(new) if not any(
            j != i and a[0] >= b[0] - EPS and a[1] >= b[1] - EPS and a[0] + a[2] <= b[0] + b[2] + EPS and
            a[1] + a[3] <= b[1] + b[3] + EPS and (a != b or j < i) for j, b in enumerate(new))]
        self.free = new


ORDERS = {"area": lambda p: -(p[1] * p[2]), "height": lambda p: (-max(p[1], p[2]), -(p[1] * p[2])),
          "width": lambda p: (-p[1], -p[2]), "perimeter": lambda p: -(p[1] + p[2])}


def pack(pieces: list[tuple], width: float, length: float, gap: float, rotate: bool = True,
         obstacles: list[tuple] = ()) -> tuple[list[tuple], list, float]:
    """Coloca cajas `pieces` = [(clave, w, h, puede_girar)] en [0, width] × [0, length], con `gap` entre ellas y
    sin pisar `obstacles` = [(x, y, w, h)]. Prueba varias ordenaciones y devuelve la que deja el film más corto:
    (colocadas [(clave, x, y, girada)], sin sitio [claves], largo usado). Cada caja se infla `gap` por la derecha
    y por abajo; el área se infla igual para que lo pegado al borde no pierda nada."""
    best = None
    for order in ORDERS.values():
        mr = MaxRects(0.0, 0.0, width + gap, length + gap)
        for ox, oy, ow, oh in obstacles:
            mr.place(ox, oy, ow + gap, oh + gap)
        done, left, bottom = [], [], max((oy + oh for _, oy, _, oh in obstacles), default=0.0)
        for p in sorted(pieces, key=order):
            key, w, h, can = p
            f = mr.find(w + gap, h + gap, rotate and can)
            if f is None:
                left.append(key)
                continue
            _, x, y, rw, rh, r = f
            mr.place(x, y, rw, rh)
            done.append((key, x, y, r))
            bottom = max(bottom, y + rh - gap)
        score = (len(left), bottom)
        if best is None or score < best[0]:
            best = (score, done, left, bottom)
    return best[1], best[2], best[3]


def fits(sheet: dict, d: dict) -> bool:
    """¿Cabe una copia de `d` en la plancha vacía?"""
    w, h = design_box(d)
    W, L = sheet["width_mm"] - 2 * sheet["margin_mm"], (sheet["length_mm"] or sheet["max_length_mm"]) - 2 * sheet["margin_mm"]
    return (w <= W + 1e-6 and h <= L + 1e-6) or (sheet["rotate"] and h <= W + 1e-6 and w <= L + 1e-6)


def auto_layout(doc: dict, sheet: dict, only_missing: bool = False, cut_mm: float = 0.0) -> dict:
    """Propuesta automática de la plancha. Quita los elementos sin candado (o, con `only_missing`, los deja donde
    están) y coloca las copias que hagan falta de cada diseño con tamaño. Devuelve {"placed", "left", "length_mm",
    "kept"}; lo que no cabe en una plancha de largo fijo queda en "left" ({diseño: copias}). `cut_mm` = distancia del
    corte: las copias se separan lo bastante para que dos cortes no se pisen."""
    designs = {d["id"]: d for d in doc["designs"]}
    if not only_missing:
        sheet["items"] = [it for it in sheet["items"] if it["locked"]]
    fixed = rects(sheet, designs)
    m = max(sheet["margin_mm"], cut_mm)
    gap = max(sheet["gap_mm"], 2 * cut_mm + 0.5) if cut_mm else sheet["gap_mm"]
    length = sheet["length_mm"] or sheet["max_length_mm"]
    obstacles = [(x - m, y - m, w, h) for x, y, w, h in fixed.values()]
    pieces = []
    for did, n in missing(doc).items():
        d = designs[did]
        box = design_box(d)
        for k in range(n):
            pieces.append(((did, k), box[0], box[1], sheet["rotate"]))
    done, left, _ = pack(pieces, sheet["width_mm"] - 2 * m, length - 2 * m, gap, sheet["rotate"],
                         obstacles)
    for (did, _k), x, y, r in done:
        sheet["items"].append({"id": new_id("i"), "design": did, "x": round(x + m, 3), "y": round(y + m, 3),
                               "rot": 90 if r else 0, "locked": False})
    left_count: dict = {}
    for did, _k in left:
        left_count[did] = left_count.get(did, 0) + 1
    return {"placed": len(done), "left": left_count, "length_mm": used_length(sheet, designs), "kept": len(fixed)}


# ------------------------------------------------------------------ edición
def item(sheet: dict, iid: str) -> dict | None:
    return next((it for it in sheet["items"] if it["id"] == iid), None)


def add_item(sheet: dict, design_id: str, x: float | None = None, y: float | None = None,
             designs: dict | None = None) -> dict:
    """Una copia más del diseño; sin posición, debajo de todo lo colocado."""
    if x is None or y is None:
        r = rects(sheet, designs or {})
        x = sheet["margin_mm"]
        y = max((ry + rh for rx, ry, rw, rh in r.values()), default=sheet["margin_mm"] - sheet["gap_mm"]) + \
            sheet["gap_mm"]
    it = clean_item({"design": design_id, "x": x, "y": y})
    sheet["items"].append(it)
    return it


def duplicate_items(sheet: dict, ids: list[str], designs: dict) -> list[dict]:
    """Copias de los elementos a la derecha (o debajo si no caben)."""
    out = []
    r = rects(sheet, designs)
    for iid in ids:
        src = item(sheet, iid)
        if src is None or iid not in r:
            continue
        x, y, w, h = r[iid]
        nx, ny = x + w + sheet["gap_mm"], y
        if nx + w > sheet["width_mm"] - sheet["margin_mm"] + EPS:
            nx, ny = x, y + h + sheet["gap_mm"]
        it = clean_item(dict(src, id=new_id("i"), x=nx, y=ny, locked=False))
        sheet["items"].append(it)
        out.append(it)
    return out


def copy_items(sheet: dict, ids: list[str]) -> list[dict]:
    """Los elementos elegidos, para pegarlos en esta u otra plancha del mismo trabajo."""
    return [dict(it) for it in sheet["items"] if it["id"] in set(ids)]


def paste_items(sheet: dict, copied: list[dict], designs: dict) -> list[dict]:
    """Pega lo copiado con la misma disposición: en su sitio si está libre y, si no, debajo de todo lo que hay."""
    copied = [c for c in copied if c["design"] in designs]
    new = [clean_item(dict(c, id=new_id("i"), locked=False)) for c in copied]
    if not new:
        return []
    have, mine = rects(sheet, designs), rects({"items": new}, designs)
    if any(_overlap(a, b, sheet["gap_mm"]) for a in mine.values() for b in have.values()):
        top = max(y + h for _, y, _, h in have.values()) + sheet["gap_mm"]
        dy = top - min(y for _, y, _, _ in mine.values())
        for it in new:
            it["y"] = round(it["y"] + dy, 3)
    sheet["items"] += new
    return new


def move_items(sheet: dict, ids: list[str], dx: float, dy: float) -> None:
    for it in sheet["items"]:
        if it["id"] in ids and not it["locked"]:
            it["x"], it["y"] = round(it["x"] + dx, 3), round(it["y"] + dy, 3)


def rotate_items(sheet: dict, ids: list[str], designs: dict) -> None:
    """Gira 90° cada elemento alrededor de su centro."""
    r = rects(sheet, designs)
    for it in sheet["items"]:
        if it["id"] in ids and not it["locked"] and it["id"] in r:
            x, y, w, h = r[it["id"]]
            cx, cy = x + w / 2, y + h / 2
            it["rot"] = (it["rot"] + 90) % 360
            it["x"], it["y"] = round(cx - h / 2, 3), round(cy - w / 2, 3)


def remove_items(sheet: dict, ids: list[str]) -> int:
    n = len(sheet["items"])
    sheet["items"] = [it for it in sheet["items"] if it["id"] not in ids]
    return n - len(sheet["items"])


def set_locked(sheet: dict, ids: list[str], on: bool) -> None:
    for it in sheet["items"]:
        if it["id"] in ids:
            it["locked"] = bool(on)


def align(sheet: dict, ids: list[str], designs: dict, how: str) -> None:
    """Alinea lo elegido (sin candado) entre sí: left, right, top, bottom, hcenter, vcenter. Con uno solo, contra la
    zona imprimible."""
    r = {k: v for k, v in rects(sheet, designs).items() if k in ids}
    if not r:
        return
    if len(r) == 1:
        x0, y0, x1, y1 = printable(sheet, used_length(sheet, designs))
    else:
        x0 = min(x for x, y, w, h in r.values())
        y0 = min(y for x, y, w, h in r.values())
        x1 = max(x + w for x, y, w, h in r.values())
        y1 = max(y + h for x, y, w, h in r.values())
    for it in sheet["items"]:
        if it["id"] not in r or it["locked"]:
            continue
        x, y, w, h = r[it["id"]]
        nx = {"left": x0, "right": x1 - w, "hcenter": (x0 + x1 - w) / 2}.get(how, x)
        ny = {"top": y0, "bottom": y1 - h, "vcenter": (y0 + y1 - h) / 2}.get(how, y)
        it["x"], it["y"] = round(nx, 3), round(ny, 3)


def distribute(sheet: dict, ids: list[str], designs: dict, axis: str = "h") -> None:
    """Reparte lo elegido con el mismo hueco entre cajas (h = en horizontal, v = en vertical)."""
    r = {k: v for k, v in rects(sheet, designs).items() if k in ids}
    if len(r) < 3:
        return
    i0, i1 = (0, 2) if axis == "h" else (1, 3)
    order = sorted(r, key=lambda k: r[k][i0])
    start = r[order[0]][i0]
    end = r[order[-1]][i0] + r[order[-1]][i1]
    gap = (end - start - sum(r[k][i1] for k in order)) / (len(order) - 1)
    pos = start
    for k in order:
        it = item(sheet, k)
        if not it["locked"]:
            it["x" if axis == "h" else "y"] = round(pos, 3)
        pos += r[k][i1] + gap


def snap(v: float, grid: float) -> float:
    return round(round(v / grid) * grid, 3) if grid > 0 else v


# ------------------------------------------------------------------ cifras
def metrics(sheet: dict, designs: dict, opaque: dict | None = None, price_per_m: float | None = None) -> dict:
    """Cifras de la plancha. `opaque` = {id de diseño: fracción de su caja con tinta} (de la imagen preparada);
    sin ella se cuenta la caja entera y `opaque_known` es False."""
    L = used_length(sheet, designs)
    x0, y0, x1, y1 = printable(sheet, L)
    usable = max(0.0, (x1 - x0) * (y1 - y0))
    total = sheet["width_mm"] * L
    r = rects(sheet, designs)
    boxes = sum(w * h for x, y, w, h in r.values())
    known = opaque is not None
    ink = 0.0
    for it in sheet["items"]:
        if it["id"] in r:
            frac = (opaque or {}).get(it["design"], 1.0) if known else 1.0
            ink += r[it["id"]][2] * r[it["id"]][3] * frac
    return {"width_mm": sheet["width_mm"], "length_mm": L, "film_m": L / 1000.0, "total_mm2": total,
            "usable_mm2": usable, "boxes_mm2": boxes, "ink_mm2": ink, "waste_mm2": max(0.0, total - ink),
            "efficiency": ink / total if total else 0.0, "box_efficiency": boxes / total if total else 0.0,
            "items": len(sheet["items"]), "opaque_known": known,
            "cost": (L / 1000.0) * price_per_m if price_per_m else None}
