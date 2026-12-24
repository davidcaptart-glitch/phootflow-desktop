"""Documento de croquis («phootflow-sketch», versión 1), sin Qt.

```json
{"format": "phootflow-sketch", "version": 1, "units": "mm", "next": 7,
 "entities": [{"id": "e1", "type": "point", "p": [0, 0]},
              {"id": "e2", "type": "point", "p": [40, 0]},
              {"id": "e3", "type": "line", "a": "e1", "b": "e2"},
              {"id": "e4", "type": "circle", "c": "e1", "r": 9.5},
              {"id": "e5", "type": "arc", "c": "e1", "s": "e2", "e": "e6", "ccw": true}, …],
 "constraints": [{"id": "c1", "type": "tangent", "of": ["e4", "e3"]}],
 "dims": [{"id": "d1", "type": "radius", "of": ["e4"], "value": 9.5, "at": [12, 8], "driving": false}]}
```

- **Puntos compartidos.** Línea, círculo, arco y elipse se apoyan en entidades `point` por id (como el croquis de
  FreeCAD): dos líneas que se tocan comparten el punto, y las restricciones tendrán dónde agarrarse.
- **Entidades:** `point` {p}; `line` {a, b}; `circle` {c, r}; `arc` {c, s, e, ccw} (centro, inicio y fin; ver
  abajo qué manda); `ellipse` {c, major [x, y] (semieje mayor como vector), ratio
  (menor / mayor, 0 < ratio ≤ 1), t0, t1 (parámetro; 0 y 2π = entera)}; `bspline` {degree, poles [[x, y]…], knots,
  weights (None = no racional)}. Todas con `construction` (no forma contornos) y `layer` opcionales.
- **El arco está sobredeterminado** (centro, inicio y fin): **mandan el centro y el inicio** (dan el radio) y el fin
  solo da el ángulo donde acaba. Se valida al crearlo (`add_arc`) y al mover un punto (`move_point` devuelve las
  incidencias); un arco cuyos dos radios difieren más de `tol.LINEAR` es una incidencia (`issues`, `problems`) y
  los contornos no lo cierran: nunca se dibuja otra cosa en silencio.
- **Restricciones y cotas** se guardan y se validan (`CONSTRAINT_TYPES`, `DIM_TYPES`), pero **no se resuelven**
  todavía: `value` es un número o {"expr": …}; `driving` dice si la cota manda (cuando haya solucionador).
- Una entidad nacida de partir otra guarda `from` = el id de la original (enlace vivo con FORMS, §6.10).
- Las claves que no conoce se conservan (`clean`), igual que el resto de documentos de PhootFlow.
"""
from __future__ import annotations

import copy
import json
import math

from . import tol

FORMAT = "phootflow-sketch"
VERSION = 1
ENTITY_TYPES = ("point", "line", "circle", "arc", "ellipse", "bspline")
CURVE_TYPES = ENTITY_TYPES[1:]
# Reservadas para el solucionador (aún no se resuelven): qué entidades toca cada una se comprueba al validar.
CONSTRAINT_TYPES = ("coincident", "point_on", "midpoint", "horizontal", "vertical", "parallel", "perpendicular",
                    "tangent", "equal", "concentric", "symmetric", "fixed", "distance", "distance_x", "distance_y",
                    "radius", "diameter", "angle", "length")
DIM_TYPES = ("linear", "aligned", "horizontal", "vertical", "radius", "diameter", "angle", "arc_length")
POINT_REFS = {"line": ("a", "b"), "circle": ("c",), "arc": ("c", "s", "e"), "ellipse": ("c",)}


# ------------------------------------------------------------------ crear

def new_sketch(units: str = "mm") -> dict:
    if units not in tol.UNITS:
        raise ValueError(f"Unidad desconocida: {units}")
    return {"format": FORMAT, "version": VERSION, "units": units, "next": 1, "entities": [], "constraints": [],
            "dims": []}


_IDS: dict = {"sk": None, "sig": None, "set": None}
_ID_KEYS = ("entities", "constraints", "dims")


def _used_ids(sk: dict) -> set:
    """Los ids en uso. Se recuerdan del último croquis: si solo se ha añadido al final de sus listas (sin mover ni
    renombrar lo de antes, y con el último igual), se completa; si no, se rehace. Así añadir miles de entidades
    (un DXF) no recorre el croquis entero cada vez."""
    lists = [sk.get(k, []) for k in _ID_KEYS]
    sig = tuple((id(L), len(L), L[-1].get("id") if L else None) for L in lists)
    c = _IDS
    if c["sk"] is sk and c["sig"] is not None:
        if c["sig"] == sig:
            return c["set"]
        ok = True
        for L, (lid, n, last) in zip(lists, c["sig"]):
            if id(L) != lid or len(L) < n or (n and L[n - 1].get("id") != last):
                ok = False
                break
        if ok:
            for L, (_, n, _) in zip(lists, c["sig"]):
                c["set"].update(x["id"] for x in L[n:])
            c["sig"] = sig
            return c["set"]
    c.update(sk=sk, sig=sig, set={x["id"] for L in lists for x in L})
    return c["set"]


def new_id(sk: dict, prefix: str = "e") -> str:
    """Id nuevo y estable: el contador del documento solo sube (nunca se reutiliza un id borrado)."""
    used = _used_ids(sk)
    n = int(sk.get("next", 1))
    while f"{prefix}{n}" in used:
        n += 1
    sk["next"] = n + 1
    return f"{prefix}{n}"


def _add(sk: dict, ent: dict, construction: bool = False, layer: str | None = None, **extra) -> str:
    ent["id"] = new_id(sk)
    if construction:
        ent["construction"] = True
    if layer:
        ent["layer"] = layer
    ent.update(extra)
    sk["entities"].append(ent)
    return ent["id"]


def _pt(sk: dict, p, **kw) -> str:
    """Un id de punto: el que se da, o un punto nuevo en las coordenadas dadas."""
    if isinstance(p, str):
        if get(sk, p).get("type") != "point":
            raise ValueError(f"{p} no es un punto")
        return p
    return add_point(sk, p[0], p[1], **kw)


def add_point(sk: dict, x: float, y: float, construction: bool = False, **kw) -> str:
    return _add(sk, {"type": "point", "p": [float(x), float(y)]}, construction, **kw)


def add_line(sk: dict, a, b, construction: bool = False, **kw) -> str:
    """Línea entre dos puntos (ids o coordenadas; las coordenadas crean puntos nuevos)."""
    pa, pb = _pt(sk, a, construction=construction), _pt(sk, b, construction=construction)
    if _dist(xy(sk, pa), xy(sk, pb)) <= tol.LINEAR:
        raise ValueError("Una línea necesita dos puntos distintos")
    return _add(sk, {"type": "line", "a": pa, "b": pb}, construction, **kw)


def add_circle(sk: dict, c, r: float, construction: bool = False, **kw) -> str:
    if not r > tol.LINEAR:
        raise ValueError("El radio debe ser positivo")
    return _add(sk, {"type": "circle", "c": _pt(sk, c, construction=True), "r": float(r)}, construction, **kw)


def add_arc(sk: dict, c, s, e, ccw: bool = True, construction: bool = False, **kw) -> str:
    """Arco de centro `c` de `s` a `e` (ids o coordenadas), en sentido antihorario si `ccw`."""
    pc = _pt(sk, c, construction=True)
    ps, pe = _pt(sk, s, construction=construction), _pt(sk, e, construction=construction)
    r1, r2 = _dist(xy(sk, pc), xy(sk, ps)), _dist(xy(sk, pc), xy(sk, pe))
    if r1 <= tol.LINEAR or abs(r1 - r2) > tol.LINEAR:
        raise ValueError(f"El inicio y el fin del arco no están a la misma distancia del centro ({r1} y {r2})")
    if _dist(xy(sk, ps), xy(sk, pe)) <= tol.LINEAR:
        raise ValueError("Un arco con el inicio y el fin juntos es un círculo")
    return _add(sk, {"type": "arc", "c": pc, "s": ps, "e": pe, "ccw": bool(ccw)}, construction, **kw)


def add_arc_angles(sk: dict, c, r: float, a0: float, a1: float, ccw: bool = True, **kw) -> str:
    """Arco por centro, radio y ángulos (radianes, desde +x)."""
    pc = _pt(sk, c, construction=True)
    cx, cy = xy(sk, pc)
    s = (cx + r * math.cos(a0), cy + r * math.sin(a0))
    e = (cx + r * math.cos(a1), cy + r * math.sin(a1))
    return add_arc(sk, pc, s, e, ccw, **kw)


def add_ellipse(sk: dict, c, major, ratio: float, t0: float = 0.0, t1: float = tol.TAU,
                construction: bool = False, **kw) -> str:
    """Elipse (o arco de elipse de t0 a t1, antihorario) de centro `c`, semieje mayor `major` (vector)."""
    mx, my = float(major[0]), float(major[1])
    if math.hypot(mx, my) <= tol.LINEAR or not 0 < ratio <= 1:
        raise ValueError("La elipse necesita un semieje mayor y una proporción entre 0 y 1")
    return _add(sk, {"type": "ellipse", "c": _pt(sk, c, construction=True), "major": [mx, my],
                     "ratio": float(ratio), "t0": float(t0), "t1": float(t1)}, construction, **kw)


def clamped_knots(n_poles: int, degree: int) -> list[float]:
    """Nudos sujetos y uniformes en [0, 1]: la curva empieza y acaba en el primer y el último polo."""
    inner = n_poles - degree - 1
    return [0.0] * (degree + 1) + [(i + 1) / (inner + 1) for i in range(inner)] + [1.0] * (degree + 1)


def add_bspline(sk: dict, poles, degree: int = 3, knots=None, weights=None, construction: bool = False,
                **kw) -> str:
    ent = {"type": "bspline", "degree": int(degree), "poles": [[float(x), float(y)] for x, y in poles],
           "knots": [float(k) for k in knots] if knots is not None else clamped_knots(len(poles), int(degree)),
           "weights": [float(w) for w in weights] if weights is not None else None}
    bad = _check_bspline(ent)
    if bad:
        raise ValueError(bad)
    return _add(sk, ent, construction, **kw)


def add_constraint(sk: dict, kind: str, of: list[str], value=None, driving: bool = True, **kw) -> str:
    """Restricción guardada como dato (el solucionador vendrá después)."""
    if kind not in CONSTRAINT_TYPES:
        raise ValueError(f"Restricción desconocida: {kind}")
    c = {"id": new_id(sk, "c"), "type": kind, "of": list(of), "driving": bool(driving)}
    if value is not None:
        c["value"] = value
    c.update(kw)
    sk["constraints"].append(c)
    return c["id"]


def add_dim(sk: dict, kind: str, of: list[str], at=None, value=None, driving: bool = False, **kw) -> str:
    """Cota como dato: qué mide (`of`), dónde se dibuja (`at`) y su valor (medido si no se da)."""
    if kind not in DIM_TYPES:
        raise ValueError(f"Cota desconocida: {kind}")
    d = {"id": new_id(sk, "d"), "type": kind, "of": list(of), "driving": bool(driving),
         "at": [float(at[0]), float(at[1])] if at is not None else None}
    d["value"] = measure(sk, d) if value is None else value
    d.update(kw)
    sk["dims"].append(d)
    return d["id"]


# ------------------------------------------------------------------ leer

_POS: dict = {"list": None, "pos": None, "n": 0}


def get(sk: dict, eid: str) -> dict:
    """La entidad con ese id. Recuerda la posición de cada id de la última lista consultada y comprueba que en esa
    posición sigue ese id (si no, la rehace): siempre devuelve lo que hay ahora en la lista."""
    L = sk["entities"]
    c = _POS
    if c["list"] is not L:
        c.update(list=L, pos={x["id"]: i for i, x in enumerate(L)}, n=len(L))
        fresh = True
    else:
        fresh = False
        if len(L) > c["n"]:                                          # lo añadido al final
            c["pos"].update((L[i]["id"], i) for i in range(c["n"], len(L)))
            c["n"] = len(L)
    while True:
        i = c["pos"].get(eid)
        if i is not None and i < len(L) and L[i]["id"] == eid:
            return L[i]
        if fresh:
            raise KeyError(eid)
        c.update(pos={x["id"]: i for i, x in enumerate(L)}, n=len(L))   # algo se movió o se renombró: rehacer
        fresh = True


def used_points(sk: dict) -> set:
    """Los ids de punto en los que se apoya alguna entidad (de una pasada)."""
    out = set()
    for e in sk["entities"]:
        for k in POINT_REFS.get(e["type"], ()):
            if e.get(k):
                out.add(e[k])
    return out


def index(sk: dict) -> dict:
    return {x["id"]: x for x in sk["entities"]}


def xy(sk: dict, pid: str) -> tuple[float, float]:
    p = get(sk, pid)["p"]
    return float(p[0]), float(p[1])


def curves(sk: dict, include_construction: bool = True) -> list[dict]:
    return [e for e in sk["entities"] if e["type"] in CURVE_TYPES
            and (include_construction or not e.get("construction"))]


def radius(sk: dict, ent: dict) -> float:
    if ent["type"] == "circle":
        return float(ent["r"])
    if ent["type"] == "arc":
        return _dist(xy(sk, ent["c"]), xy(sk, ent["s"]))
    raise ValueError(f"{ent['type']} no tiene radio")


def users(sk: dict, pid: str) -> list[str]:
    """Entidades que se apoyan en el punto `pid`."""
    return [e["id"] for e in sk["entities"] if any(e.get(k) == pid for k in POINT_REFS.get(e["type"], ()))]


def arc_error(sk: dict, ent: dict) -> float:
    """Diferencia entre el radio del fin y el del inicio de un arco (0 si cuadra)."""
    c = xy(sk, ent["c"])
    return abs(_dist(c, xy(sk, ent["e"])) - _dist(c, xy(sk, ent["s"])))


def issues(sk: dict, ids=None) -> list[dict]:
    """Incidencias de la geometría que no se arreglan solas (hoy: arcos con los dos radios distintos)."""
    out = []
    for e in sk["entities"]:
        if e["type"] != "arc" or (ids is not None and e["id"] not in ids):
            continue
        try:
            err = arc_error(sk, e)
        except KeyError:
            continue
        if err > tol.LINEAR:
            out.append({"kind": "arc_radius", "ent": e["id"], "p": xy(sk, e["e"]), "error": err,
                        "message": f"El fin del arco no está a su radio: le sobran o faltan {f'{err:.6f}'.replace('.', ',')} mm "
                                   f"(mandan el centro y el inicio)"})
    return out


def move_point(sk: dict, pid: str, x: float, y: float) -> list[dict]:
    """Mueve un punto (en su sitio) y devuelve las incidencias que deja en lo que se apoya en él. No corrige nada:
    quien llama decide si lo deshace, mueve también el otro extremo o lo deja marcado."""
    pt = get(sk, pid)
    if pt["type"] != "point":
        raise ValueError(f"{pid} no es un punto")
    pt["p"] = [float(x), float(y)]
    return issues(sk, set(users(sk, pid)))


def measure(sk: dict, dim: dict) -> float | None:
    """El valor que mide una cota sobre la geometría actual (mm o radianes)."""
    from . import geom as GE
    ents = [get(sk, i) for i in dim["of"]]
    k = dim["type"]
    if k in ("radius", "diameter") and ents and ents[0]["type"] in ("circle", "arc"):
        r = radius(sk, ents[0])
        return r if k == "radius" else 2 * r
    if k == "arc_length" and ents:
        return GE.curve(sk, ents[0]).length()
    pts = []
    for e in ents:
        if e["type"] == "point":
            pts.append(xy(sk, e["id"]))
        elif e["type"] == "line":
            pts += [xy(sk, e["a"]), xy(sk, e["b"])]
    if k == "angle" and len(ents) == 2 and all(e["type"] == "line" for e in ents):
        d1, d2 = (_sub(xy(sk, e["b"]), xy(sk, e["a"])) for e in ents)
        a = abs(math.atan2(d1[0] * d2[1] - d1[1] * d2[0], d1[0] * d2[0] + d1[1] * d2[1]))
        return a
    if len(pts) >= 2:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        if k == "horizontal":
            return abs(x1 - x0)
        if k == "vertical":
            return abs(y1 - y0)
        if k in ("linear", "aligned"):
            return math.hypot(x1 - x0, y1 - y0)
    return None


# ------------------------------------------------------------------ comprobar y limpiar

def _check_bspline(e: dict) -> str:
    p, poles, knots, w = e.get("degree"), e.get("poles") or [], e.get("knots") or [], e.get("weights")
    if not isinstance(p, int) or p < 1:
        return "El grado de la B-spline debe ser 1 o más"
    if len(poles) < p + 1:
        return f"Una B-spline de grado {p} necesita al menos {p + 1} polos"
    if len(knots) != len(poles) + p + 1:
        return f"La B-spline necesita {len(poles) + p + 1} nudos y tiene {len(knots)}"
    if any(b < a for a, b in zip(knots, knots[1:])):
        return "Los nudos de la B-spline deben ir en orden"
    if not knots[len(poles)] > knots[p]:
        return "Los nudos de la B-spline no dejan dominio"
    if w is not None and (len(w) != len(poles) or any(not x > 0 for x in w)):
        return "Los pesos de la B-spline deben ser positivos, uno por polo"
    return ""


def problems(sk: dict) -> list[str]:
    """Lo que no cuadra en el documento (vacío = bien). No cambia nada."""
    out = []
    if sk.get("format") != FORMAT:
        out.append(f"No es un croquis de PhootFlow ({sk.get('format')})")
    if sk.get("units") not in tol.UNITS:
        out.append(f"Unidad desconocida: {sk.get('units')}")
    idx, seen = {}, set()
    for x in sk.get("entities", []) + sk.get("constraints", []) + sk.get("dims", []):
        if x.get("id") in seen:
            out.append(f"Id repetido: {x.get('id')}")
        seen.add(x.get("id"))
    for e in sk.get("entities", []):
        idx[e.get("id")] = e
    for e in sk.get("entities", []):
        t, i = e.get("type"), e.get("id")
        if t not in ENTITY_TYPES:
            out.append(f"{i}: tipo desconocido «{t}»")
            continue
        for k in POINT_REFS.get(t, ()):
            if idx.get(e.get(k), {}).get("type") != "point":
                out.append(f"{i}: «{k}» no es un punto del croquis")
        if any(idx.get(e.get(k), {}).get("type") != "point" for k in POINT_REFS.get(t, ())):
            continue
        if t == "circle" and not float(e.get("r", 0)) > 0:
            out.append(f"{i}: radio no positivo")
        if t == "arc":
            r1 = _dist(xy(sk, e["c"]), xy(sk, e["s"]))
            r2 = _dist(xy(sk, e["c"]), xy(sk, e["e"]))
            if abs(r1 - r2) > tol.LINEAR:
                out.append(f"{i}: el inicio y el fin no están a la misma distancia del centro")
        if t == "ellipse" and not 0 < float(e.get("ratio", 0)) <= 1:
            out.append(f"{i}: proporción de la elipse fuera de (0, 1]")
        if t == "bspline":
            bad = _check_bspline(e)
            if bad:
                out.append(f"{i}: {bad}")
    for k, types in (("constraints", CONSTRAINT_TYPES), ("dims", DIM_TYPES)):
        for c in sk.get(k, []):
            if c.get("type") not in types:
                out.append(f"{c.get('id')}: tipo desconocido «{c.get('type')}»")
            for r in c.get("of", []):
                if r not in idx:
                    out.append(f"{c.get('id')}: se refiere a «{r}», que no existe")
    return out


def clean(data: dict) -> dict:
    """Copia normalizada de un croquis leído (números a float, listas que faltan), sin perder claves que no
    conoce. No valida: para eso, `problems`."""
    sk = copy.deepcopy(data)
    sk.setdefault("format", FORMAT)
    sk.setdefault("version", VERSION)
    sk.setdefault("units", "mm")
    for k in ("entities", "constraints", "dims"):
        sk[k] = list(sk.get(k) or [])
    for e in sk["entities"]:
        if "p" in e:
            e["p"] = [float(v) for v in e["p"]]
        for k in ("r", "ratio", "t0", "t1"):
            if k in e:
                e[k] = float(e[k])
        if "major" in e:
            e["major"] = [float(v) for v in e["major"]]
        if e.get("type") == "bspline":
            e["degree"] = int(e["degree"])
            e["poles"] = [[float(x), float(y)] for x, y in e["poles"]]
            e["knots"] = [float(v) for v in e["knots"]]
            if e.get("weights") is not None:
                e["weights"] = [float(v) for v in e["weights"]]
    nums = [int(x["id"][1:]) for k in ("entities", "constraints", "dims") for x in sk[k]
            if isinstance(x.get("id"), str) and x["id"][1:].isdigit()]
    sk["next"] = max([int(sk.get("next", 1))] + [n + 1 for n in nums])
    return sk


def dumps(sk: dict) -> str:
    """JSON con los números tal cual (repr de float: ida y vuelta sin perder ni un bit)."""
    return json.dumps(sk, ensure_ascii=False, sort_keys=False)


def loads(text: str) -> dict:
    return clean(json.loads(text))


# ------------------------------------------------------------------ pequeñas ayudas

def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
