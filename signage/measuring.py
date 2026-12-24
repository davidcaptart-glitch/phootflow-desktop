"""SIGNAGE STUDIO · La lista de lo que hay que medir en cada cara y qué se hace con ello (sin ventanas), sobre `signage.survey`.

- `rows(base, cara)`: primero lo que se mide enseguida (largo, alto, entre ruedas, la puerta), que basta para estirar la plantilla; detrás,
  lo que pide `survey` para dar por buena cada parte: diagonales, cómo quedan unas partes con otras y una medida de comprobación. La lista sale
  del modelo de partida, así que los números no bailan mientras se apunta.
- `build(base, …)`: siempre desde el modelo de partida, con todo lo apuntado. Nada se da por comprobado: eso lo firma alguien (`survey.confirm`).
- Lo apuntado vive en el proyecto (`doc["measurements"]`) hasta que se usa; desde entonces, también en la ficha del vehículo.
"""
from __future__ import annotations

import copy
import math

from signage import survey as SV

FAR_MM = 20.0                      # a partir de aquí se avisa de que el modelo no se parece


def _mid(poly) -> tuple[float, float]:
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def start(base: dict, name: str, taken=()) -> dict:
    """La ficha de partida, con los extremos de cada cara y los ejes de las ruedas como puntos donde poner la cinta."""
    v = SV.from_generic(base, name, taken)
    for f, face in v["faces"].items():
        out = [tuple(map(float, q)) for q in face["outline_mm"]]
        for words, k, sign in (("Extremo de la izquierda", 0, 1), ("Extremo de la derecha", 0, -1), ("Lo más alto", 1, -1)):
            edge = min(sign * q[k] for q in out)
            at = [q for q in out if abs(sign * q[k] - edge) < 1]
            SV.add_point(v, f, sum(q[0] for q in at) / len(at), sum(q[1] for q in at) / len(at), words)
        wheels = sorted((z for z in v["zones"] if z.get("face") == f and str(z.get("name", "")).startswith("Rueda")), key=lambda z: _mid(z["poly_mm"])[0])
        if f in ("left", "right") and len(wheels) == 2:
            for z, words in zip(wheels, ("Eje de una rueda", "Eje de la otra")):
                SV.add_point(v, f, *_mid(z["poly_mm"]), words)
    return v


def _doors(v: dict, face: str) -> list[dict]:
    return [p | {"id": k} for k, p in v["panels"].items() if p.get("face") == face and p.get("printable", True)
            and str(p.get("name", "")).lower().startswith(("puerta", "portón", "persiana"))]


def _end(v: dict, face: str, pid: str, right: bool, top: bool = False) -> str:
    """La esquina de un panel que está más a un lado (y, entre las que empatan, la más baja o la más alta)."""
    pts = v["survey"]["points"][face]
    ids = v["survey"]["corners"][pid]
    x = (max if right else min)(pts[k][0] for k in ids)
    return (max if top else min)((k for k in ids if abs(pts[k][0] - x) < 5), key=lambda k: pts[k][1])


def _edge(v: dict, face: str, pid: str, a: str, b: str) -> str:
    pts = v["survey"]["points"][face]
    ids = v["survey"]["corners"][pid]
    (ax, ay), (bx, by) = pts[a], pts[b]
    cx, cy = _mid([pts[k] for k in ids])
    if abs((ids.index(a) - ids.index(b)) % len(ids)) in (1, len(ids) - 1):
        if abs(ax - bx) > abs(ay - by):
            return "lado de arriba" if (ay + by) / 2 > cy else "lado de abajo"
        left = (ax + bx) / 2 < cx
        if face in ("left", "right"):
            return "lado de delante" if left == (face == "left") else "lado de atrás"
        return "lado izquierdo" if left else "lado derecho"
    return "en diagonal"                                   # por dónde va exactamente, el dibujo


def rows(v: dict, face: str) -> list[dict]:
    """[{"key", "name", "kind", "a", "b", "check", "main", "mm" (lo que dice el modelo)}]. `v` = lo que da `start`."""
    pts = v["survey"]["points"].get(face) or {}
    ps = SV.panels_of(v, face)
    if not ps:
        return []
    out: list[dict] = []

    def row(key, name, kind, a, b=None, check=False, main=False):
        if a is None or kind != "height" and (b is None or a == b):
            return
        m = {"kind": kind, "a": a, "b": b}
        out.append({"key": key, "name": name, **m, "check": check, "main": main, "mm": SV._value(m, pts)})
    named = {t: k.split("/")[1] for k, t in v["survey"].get("labels", {}).items() if k.startswith(face + "/")}
    lo, hi = named["Extremo de la izquierda"], named["Extremo de la derecha"]
    side = face in ("left", "right")
    row("len", "Largo total" if side or face == "top" else "Ancho total", "along", lo, hi, main=True)
    if face != "top":
        row("height", "Alto", "height", named["Lo más alto"], main=True)
    if "Eje de una rueda" in named:
        row("wheels", "Entre ruedas", "along", named["Eje de una rueda"], named["Eje de la otra"], main=True)
    if side:
        front = min if face == "left" else max
        doors = sorted(_doors(v, face), key=lambda p: _mid(p["poly_mm"])[0], reverse=face == "right")
        if doors:
            d = doors[0]["id"]                                    # la del conductor o la del copiloto
            back, tail = _end(v, face, d, face == "left"), hi if front is min else lo
            row("door_end", "De la puerta al final", "along", back, tail, main=True)
            row("door", "Ancho de la puerta", "along", _end(v, face, d, face == "right"), back, main=True)
    # lo que falta para poder fabricar
    w = copy.deepcopy(v)
    w["survey"]["measures"] = [{"id": f"m{i}", "face": face, "kind": r["kind"], "a": r["a"], "b": r["b"], "mm": r["mm"], "check": False}
                               for i, r in enumerate(out)]

    def more(pid, a, b, check=False, again=False):
        nm = v["panels"][pid]["name"] if pid else ""
        words = f"{nm}, {_edge(v, face, pid, a, b)}" if pid else "De una parte a otra"
        row(f"{'c' if check else 'd'}:{a}-{b}", words + (" (otra vez, comprobar)" if again else " (comprobar)" if check else ""), "dist", a, b, check)
        w["survey"]["measures"].append({"id": f"m{len(w['survey']['measures'])}", "face": face, "kind": "dist", "a": a, "b": b, "mm": 1.0, "check": check})
    for p in ps:
        for a, b in SV.suggest(w, face, w["survey"]["corners"][p]):
            more(p, a, b)
    for a, b in SV.joined(w, face, ps):
        more(None, a, b)
    used = {frozenset((r["a"], r["b"])) for r in out}
    for p in ps:
        ids = v["survey"]["corners"][p]
        if any(r["check"] and {r["a"], r["b"]} <= set(ids) for r in out):
            continue
        free = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:] if frozenset((a, b)) not in used]
        every = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
        more(p, *max(free or every, key=lambda q: math.dist(pts[q[0]], pts[q[1]])), True, not free)
    return out


# ------------------------------------------------------------------ lo apuntado
def noted(doc: dict, v: dict | None, face: str) -> dict:
    """{"mm": {clave: medida}, "by", "when"} de una cara: lo del proyecto o, si no ha apuntado nada, lo que ya trae la ficha medida."""
    m = doc["measurements"].get(face)
    if m:
        return {"mm": {str(k): float(x) for k, x in (m.get("mm") or {}).items() if isinstance(x, (int, float)) and x > 0},
                "by": str(m.get("by") or ""), "when": str(m.get("when") or "")}
    got = [x for x in ((v or {}).get("survey") or {}).get("measures", []) if x["face"] == face and x.get("note")]
    return {"mm": {x["note"]: x["mm"] for x in got}, "by": got[-1]["by"] if got else "", "when": got[-1]["when"] if got else ""}


def far(rs: list[dict], mm: dict) -> list[str]:
    """Los nombres de lo principal que se aparta del modelo."""
    say = {"len": "el largo", "height": "el alto", "wheels": "la distancia entre ruedas", "door_end": "lo que hay de la puerta al final",
           "door": "el ancho de la puerta"}
    return [say[r["key"]] for r in sorted(rs, key=lambda r: r["key"] != "height") if r["main"] and r["key"] in mm and abs(mm[r["key"]] - r["mm"]) >= FAR_MM]


def build(base: dict, name: str, doc: dict, old: dict | None = None, tol: float | None = None, taken=()) -> tuple[dict, list[str]]:
    """La ficha con todo lo apuntado, cara a cara. Devuelve (ficha, caras que han cambiado de forma). Lo confirmado antes se conserva: si algo
    ha cambiado, `survey.state` dice «changed»."""
    v = start(base, name, taken)
    if old is not None:
        v["id"], v["name"], v["model_version"] = old["id"], old["name"], old.get("model_version", 1)
        v["survey"]["confirmed"] = copy.deepcopy(old["survey"]["confirmed"])
    v["survey"]["tol_mm"] = tol
    first, done = copy.deepcopy(v), []
    for f in list(v["faces"]):
        n = noted(doc, old, f)
        rs = {r["key"]: r for r in rows(first, f)} if n["mm"] else {}
        for k, mm in n["mm"].items():
            if r := rs.get(k):
                SV.add(v, f, r["kind"], r["a"], r["b"], mm, n["by"], n["when"], r["check"], k)
        if any(m["face"] == f and not m["check"] for m in v["survey"]["measures"]):
            SV.fit(v, f)
            done.append(f)
    return SV._refresh(v), done


def signable(v: dict) -> dict[str, list[str]]:
    """{cara: partes a las que solo les falta que alguien lo firme}."""
    out = {f: [p for p in SV.panels_of(v, f) if SV.state(v, f, p) in ("confirm", "changed")] for f in v["faces"]}
    return {f: ps for f, ps in out.items() if ps}
