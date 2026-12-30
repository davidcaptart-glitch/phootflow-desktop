"""VECTOR · contornos de la capa técnica (D-216, pieza 5; sin Qt).

Lo que FORMS podrá extruir o girar: `check(doc, capa)` lee el croquis de la capa (`vector_technical.sketch_of`) y
pasa las incidencias de `sketch2d.profile.profiles` a frases para el panel (`Report`):
- «Abierto aquí»: cada hueco una vez (las dos puntas sueltas que están más cerca la una de la otra van juntas) con
  dónde está y cuánto falta para cerrar;
- «Se cruza aquí»: dos curvas que se cortan fuera de sus extremos, o una consigo misma, nombradas por lo que son
  («el círculo de Ø 10», «la línea de 40 mm»);
- «Se juntan aquí»: más de dos curvas en un mismo punto; «El arco no cuadra»: sus dos radios no son iguales.
Sin avisos, cada región cerrada: «Contorno de 120 × 60 mm · 3 agujeros · 6 635 mm²». Lo de construcción no cuenta.
Los puntos van en mm de la capa (y hacia arriba); `world_point` los pasa al lienzo para «Ir al punto».
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import vector_technical as VTE
import vector_technical_draw as TD
from sketch2d import geom as GE
from sketch2d import model as SM
from sketch2d import profile as PR

SUBTITLE = "Lo que FORMS podrá extruir o girar. Se comprueba solo al dibujar."
TITLES = {"open": "Abierto aquí", "cross": "Se cruza aquí", "branch": "Se juntan aquí", "arc_radius": "El arco no cuadra"}
HINTS = {
    "open": "Une las dos puntas con Alargar, o mueve una hasta la otra con el imán en «Extremo».",
    "open_alone": "Dibuja lo que falta hasta cerrarlo, o bórrala si sobra.",
    "cross": "Recorta lo que sobra o mueve una de las dos. Así no se sabe qué es hueco.",
    "self": "Recorta el lazo que sobra. Así no se sabe qué es hueco.",
    "branch": "Recorta o borra la que sobra: un contorno pasa por cada punto una sola vez.",
    "arc_radius": "Mueve el extremo del arco hasta que caiga en su círculo, o vuelve a dibujarlo.",
}
SEVERITY = {"open": "error", "cross": "warn", "branch": "warn", "arc_radius": "warn"}
EMPTY = "Aún no hay nada dibujado en esta capa."
NO_CLOSED = "Aún no hay ningún contorno cerrado."


@dataclass
class Item:
    kind: str                     # open, cross, branch, arc_radius
    title: str
    where: str                    # «Esquina de abajo, izquierda · falta 0,4 mm para cerrar»
    detail: str                   # qué es («El círculo de Ø 10 pisa la línea de 40 mm»)
    hint: str                     # qué hacer
    p: tuple[float, float]        # mm de la capa
    ents: list[str] = field(default_factory=list)
    gap: float | None = None      # abierto: lo que falta para cerrar, en mm
    extra: int = 0                # cruce: otros sitios donde se cortan las mismas dos curvas
    more: list = field(default_factory=list)   # esos otros sitios (mm), para marcarlos en el lienzo

    @property
    def points(self) -> list:
        return [self.p] + list(self.more)

    @property
    def severity(self) -> str:
        return SEVERITY.get(self.kind, "warn")


@dataclass
class Closed:
    text: str                     # «Contorno de 120 × 60 mm · 3 agujeros · 6 635 mm²»
    w: float
    h: float
    holes: int
    area: float
    p: tuple[float, float]        # el centro de su caja, para «Ir al punto»


@dataclass
class Report:
    items: list[Item]
    closed: list[Closed]
    curves: int

    @property
    def ok(self) -> bool:
        return not self.items and bool(self.closed)

    def count_text(self) -> str:
        n = len(self.items)
        if n:
            return f"{n} aviso" + ("" if n == 1 else "s")
        if self.closed:
            return "todo cerrado"
        return "nada que comprobar" if not self.curves else "sin contornos cerrados"

    def empty_text(self) -> str:
        return EMPTY if not self.curves else (NO_CLOSED if not self.items and not self.closed else "")


def fmt(v: float, dec: int = 1) -> str:
    """Número a la española: 0,4 · 6 635 · 120."""
    if abs(v - round(v)) < 10 ** -(dec + 1):
        s = f"{int(round(v)):,}".replace(",", " ")
    else:
        s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    return s


def _describe(sk, eid) -> str:
    e = SM.get(sk, eid)
    t = e["type"]
    try:
        cv = GE.curve(sk, e)
    except Exception:                                     # noqa: BLE001  (sin geometría que medir)
        cv = None
    if t == "circle":
        return f"el círculo de Ø\u00a0{fmt(2 * e['r'])}"
    if t == "arc" and cv is not None:
        return f"el arco R\u00a0{fmt(cv.r)}"
    if t == "line" and cv is not None:
        return f"la línea de {fmt(cv.length())}\u00a0mm"
    return {"ellipse": "la elipse", "bspline": "la curva libre"}.get(t, "una curva")


def _where(p, box) -> str:
    """Dónde está un punto respecto de todo lo dibujado, en palabras (y sus mm)."""
    coords = f"({fmt(p[0])}; {fmt(p[1])}) mm"
    if box is None:
        return coords
    w, h = box[2] - box[0], box[3] - box[1]
    tol = 0.12
    fx = (p[0] - box[0]) / w if w > 1e-9 else 0.5
    fy = (p[1] - box[1]) / h if h > 1e-9 else 0.5
    hx = "izquierda" if fx < tol else "derecha" if fx > 1 - tol else ""
    vy = "abajo" if fy < tol else "arriba" if fy > 1 - tol else ""
    if hx and vy:
        return f"Esquina de {vy}, {hx} {coords}"
    if vy:
        return f"Lado de {vy} {coords}"
    if hx:
        return f"Lado de la {hx} {coords}"
    return f"Por dentro {coords}"


def _box(sk) -> tuple | None:
    box = None
    for e in SM.curves(sk):
        if e.get("construction"):
            continue
        try:
            b = GE.curve(sk, e).bbox()
        except Exception:                                 # noqa: BLE001
            continue
        box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    return box


def _open_items(issues, box, sk) -> list[Item]:
    ends = [it for it in issues if it.kind == "open"]
    used: set[int] = set()
    out = []

    def length(eid):
        try:
            return GE.curve(sk, SM.get(sk, eid)).length()
        except Exception:                                 # noqa: BLE001
            return 0.0

    import numpy as np
    P = np.array([it.p[:2] for it in ends], float).reshape(-1, 2)
    free = np.ones(len(ends), bool)
    same: dict[tuple, list[int]] = {}                     # las puntas de cada curva
    for k, it in enumerate(ends):
        if len(it.ents) == 1:
            same.setdefault(tuple(it.ents), []).append(k)

    def nearest(i):
        """La punta libre más cercana a la i. Las dos de una misma curva solo son un hueco si están cerca para su largo (una C casi
        cerrada); una línea suelta no «le faltan 10 mm»: va suelta."""
        d = np.hypot(P[:, 0] - P[i, 0], P[:, 1] - P[i, 1])
        d[~free] = math.inf
        d[i] = math.inf
        for k in same.get(tuple(ends[i].ents), ()):
            if k != i and d[k] < math.inf and d[k] > 0.25 * length(ends[i].ents[0]):
                d[k] = math.inf
        k = int(d.argmin())
        return (k, float(d[k])) if d[k] < math.inf else (None, math.inf)

    for i, a in enumerate(ends):
        if i in used:
            continue
        best, bd = nearest(i)
        if best is not None:
            # el más cercano de b, ¿es a? entonces el hueco es suyo
            b = ends[best]
            if nearest(best)[0] == i:
                used.update((i, best))
                free[[i, best]] = False
                p = ((a.p[0] + b.p[0]) / 2, (a.p[1] + b.p[1]) / 2)
                out.append(Item("open", TITLES["open"], f"{_where(p, box)} · falta {fmt(bd)} mm para cerrar",
                                "Las dos puntas no se tocan.", HINTS["open"], p, sorted(set(a.ents + b.ents)), bd))
                continue
        used.add(i)
        free[i] = False
        twin = next((k for k in same.get(tuple(a.ents), ()) if k not in used), None)
        if twin is not None:                              # sus dos puntas sueltas: un solo aviso
            used.add(twin)
            free[twin] = False
            name = _describe(sk, a.ents[0])
            out.append(Item("open", TITLES["open"], f"{_where(a.p, box)} · no se une a nada",
                            f"{name[0].upper() + name[1:]} va suelta: no cierra ningún contorno.",
                            HINTS["open_alone"], tuple(a.p), list(a.ents)))
            continue
        out.append(Item("open", TITLES["open"], f"{_where(a.p, box)} · esta punta no llega a nada",
                        "Una punta suelta.", HINTS["open_alone"], tuple(a.p), list(a.ents)))
    return out


def check(doc: dict, layer: dict, include_construction: bool = False) -> Report:
    sk = TD.layer_sketch(doc, layer)
    curves = [e for e in SM.curves(sk) if include_construction or not e.get("construction")]
    if not curves:
        return Report([], [], 0)
    prof = PR.profiles(sk, include_construction=include_construction)
    box = _box(sk)
    items = _open_items(prof.issues, box, sk)
    seen: set[tuple[str, tuple]] = set()
    pairs = {}
    for it in prof.issues:
        if it.kind == "open":
            continue
        key = (it.kind, (round(it.p[0], 6), round(it.p[1], 6)))
        if key in seen:                                   # el mismo cruce visto desde las dos curvas
            continue
        seen.add(key)
        where = _where(it.p, box)
        if it.kind == "cross":
            if len(it.ents) == 1:
                name = _describe(sk, it.ents[0])
                detail = name[0].upper() + name[1:] + " se cruza consigo misma."
                hint = HINTS["self"]
            else:
                pair = sorted(it.ents[:2])
                prev = pairs.get(tuple(pair))
                if prev is not None:                      # la misma pareja en otro sitio: un solo aviso
                    prev.extra += 1
                    prev.more.append(tuple(it.p))
                    prev.detail = prev.detail.split(" (en ")[0].rstrip(".") + f" (en {prev.extra + 1} sitios)."
                    continue
                a, b = (_describe(sk, e) for e in it.ents[:2])
                detail = f"{a[0].upper() + a[1:]} pisa {b}."
                hint = HINTS["cross"]
            items.append(Item("cross", TITLES["cross"], where, detail, hint, tuple(it.p), list(it.ents)))
            pairs.setdefault(tuple(sorted(it.ents)), items[-1])
        elif it.kind == "branch":
            detail = f"Se juntan {len(it.ents)} curvas en el mismo punto: no se sabe por dónde sigue el contorno."
            items.append(Item("branch", TITLES["branch"], where, detail, HINTS["branch"], tuple(it.p), list(it.ents)))
        else:
            items.append(Item(it.kind, TITLES.get(it.kind, "Aviso"), where, it.message + ".",
                              HINTS.get(it.kind, ""), tuple(it.p), list(it.ents)))
    closed = []
    for r in prof.regions:
        L = prof.loops[r.outer]
        b = L.bbox
        area = PR.region_area(prof, r)
        n = len(r.holes)
        holes = "sin agujeros" if not n else f"{n} agujero" + ("" if n == 1 else "s")
        closed.append(Closed(f"Contorno de {fmt(b[2] - b[0])} × {fmt(b[3] - b[1])} mm · {holes} · {fmt(area, 0)} mm²",
                             b[2] - b[0], b[3] - b[1], n, area, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)))
    closed.sort(key=lambda c: -c.area)
    return Report(items, closed, len(curves))


def world_point(layer: dict, p_mm) -> tuple[float, float]:
    return TD.mm_to_world(layer, *p_mm)


def active_layer(doc: dict, layer_id) -> dict | None:
    return VTE.active_technical(doc, layer_id)
